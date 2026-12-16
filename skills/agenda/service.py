"""Agenda skill: calendar and ticket event queries and creation behind ask_agenda."""

import inspect
import json
import logging

from skills.agenda.calendar import CalendarService
from common.conf_manager import cfg
from common.llm_client import clean_tool_name, extract_json, llm
from datetime import datetime
import skills.agenda.ticket_pipeline as ticket_pipeline
import re

logger = logging.getLogger(__name__)

calendar = CalendarService()

def _build_tools_prompt() -> str:
    """List public functions with their signature and docstring."""
    tools = []
    for name, fn in globals().items():
        if not inspect.isfunction(fn):
            continue
        if fn.__module__ != __name__:
            continue
        if name.startswith(("ask", "_")):
            continue

        sig = inspect.signature(fn)
        tools.append({
            "name": name,
            "signature": str(sig),
            "parameters": {
                p.name: {
                    "type": (
                        str(p.annotation)
                        if p.annotation is not inspect.Parameter.empty
                        else "str"
                    ),
                    "default": (
                        p.default
                        if p.default is not inspect.Parameter.empty
                        else None
                    ),
                }
                for p in sig.parameters.values()
            },
            "description": inspect.getdoc(fn) or "",
        })

    return cfg.agents.agenda_router.replace(
        "{{TOOLS}}",
        json.dumps(tools, indent=2, ensure_ascii=False, default=str),
    )

def _resolve_agenda(request_str: str) -> dict:
    """
    Resolve the request without executing it.
    Return {"function": "<module>.<nom>", "args": {...}} or {"error": "..."}.
    """
    local_res = llm.call(_build_tools_prompt(), request_str, model=cfg.common.llm_gateway.model.mcp)
    decision = extract_json(local_res.get('content', ''))
    if not isinstance(decision, dict):
        return {"error": f"LLM returned invalid JSON: {local_res.get('content', '')[:200]}"}

    tool_name = clean_tool_name(str(decision.get("tool") or ""))
    if not tool_name:
        return {"error": f"No Tool : {decision.get('reason', '')}"}

    fn = globals().get(tool_name)
    if not (fn and inspect.isfunction(fn) and fn.__module__ == __name__):
        return {"error": f"Unknown Tool : {tool_name}"}

    sig = inspect.signature(fn)
    args = {
        k: int(v) if sig.parameters[k].annotation is int else v
        for k, v in (decision.get("arguments") or {}).items()
        if k in sig.parameters
    }
    return {"function": f"{__name__}.{tool_name}", "args": args}

def ask_agenda(request_str: str) -> str:
    """Answer any question about the user's agenda, events, calendar, concerts or send upcoming concert's ticket to the user, or add an event or ticket (file path like ~/test2.pdf or URL)."""
    resolved = _resolve_agenda(request_str)
    if "error" in resolved:
        return resolved["error"]

    tool_name = resolved["function"].rsplit(".", 1)[1]
    if tool_name == "create_ticket_event":
        res = create_ticket_event(request_str)
        return f"Tool called: {tool_name}\n{res}"
    fn = globals()[tool_name]
    res = str(fn(**resolved["args"]))
    if cfg.debug:
        logger.info(f"Tool called: {tool_name}\n{res if len(res) < 600 else res[:600] + ' ... [truncated]'}")
        return f"Tool called: {tool_name}\n{res}"
    return res

def get_calendar_events_today() -> list[dict]:
    """Get all calendar events happening today (right now)."""
    logger.info('')
    return calendar.get_today_events()

def get_calendar_events_tomorrow() -> list[dict]:
    """Get all calendar events happening tomorrow."""
    logger.info('')
    return calendar.get_tomorrow_events()

def get_calendar_events_in_days(offset: int) -> list[dict]:
    """
    Get all calendar events happening exactly N days from today.

    Args:
        offset: Days from today (0 = today, 1 = tomorrow, 3 = in three days).
    """
    logger.info(f"offset : {offset}")
    return calendar.get_events_in_days(offset)

def get_calendar_events_this_week() -> list[dict]:
    """Get all calendar events for the current week (Monday → Sunday)."""
    logger.info('')
    return calendar.get_week_events(0)

def get_calendar_events_next_week() -> list[dict]:
    """Get all calendar events for next week (Monday → Sunday)."""
    logger.info('')
    return calendar.get_week_events(1)

def get_calendar_events_upcoming(days: int = 7) -> list[dict]:
    """
    Get all calendar events from now until N days ahead.
    Use for 'what's coming up?' or 'anything in the next 10 days?'.

    Args:
        days: Horizon in days from now (default: 7).
    """
    logger.info(f"Up to {days} days")
    return calendar.get_upcoming_events(days=days)

def get_next_calendar_event() -> dict | None:
    """Get the single next upcoming event in the calendar (any kind)."""
    logger.info(f"")
    return calendar.get_next_event()

def get_next_concert() -> dict | None:
    """Get the next upcoming concert, with its ticket PDF info if available."""
    logger.info('')
    return calendar.get_next_concert_data()

def mail_me_next_concert() -> dict:
    """
    Send an email to the user containing the next concert's details and its
    ticket PDF attached. Only use when the user explicitly asks for it by mail.
    """
    result = calendar.mail_me_next_concert()
    logger.info('result')
    return f'{result}'

def create_ticket_event(pdf: str) -> dict:
    """Add a ticket. Args: pdf - the file path (e.g. ~/test2.pdf) or http(s) URL from the user's message."""
    logger.info(f'{pdf}')
    match = re.search(r'https?://[^\s"\'<>]+|~?/[^\s"\'<>]+', pdf)
    if not match:
        return "Failed: no ticket URL or path found"
    return ticket_pipeline.create_spectacle_from_ticket(match.group(0))

def create_event_from_text(user_prompt: str) -> dict:
    """Create a calendar event from a free-form description."""
    logger.info(f'{user_prompt}')
    return ticket_pipeline.create_event_from_text(user_prompt)

TEST_CASES = [
    ("What is my agenda for today?", "get_calendar_events_today"),
    ("What is my agenda for tomorrow?", "get_calendar_events_tomorrow"),
    ("What is my agenda in 3 days?", "get_calendar_events_in_days"),
    ("What is my agenda for this week?", "get_calendar_events_this_week"),
    ("What is my agenda for next week?", "get_calendar_events_next_week"),
    ("Is there anything in the next 10 days?", "get_calendar_events_upcoming"),
    ("What is my next event?", "get_next_calendar_event"),
    ("What is my next concert?", "get_next_concert"),
    ("Mail me my next concert info", "mail_me_next_concert"),
    ("Create an event: dentist appointment tomorrow at 2pm on teams", "create_event_from_text"),
    ("Ajoute cet event à l'agenda: ~/test2.pdf", "create_ticket_event"),
    # ("Add this ticket: https://example.com/ticket.pdf", "create_ticket_event"),
    ("Tell me a joke", None),
]

def TU_agenda():
    results = []
    for label, req in TEST_CASES:
        logger.info(f"=== {label} ===> {req}")
        try:
            out = ask_agenda(label)
        except Exception:
            logger.exception("ask_agenda crashed")
            continue
        if out:
            results.append(f"{label}: {out if len(out) < 600 else out[:600] + ' ... [truncated]'}")
            logger.info(out if len(out) < 600 else out[:600] + " ... [truncated]")
    return "\n".join(results)

if __name__ == "__main__":
    TU_agenda()
