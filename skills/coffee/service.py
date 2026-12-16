"""Coffee skill: coffee machine control (power, brew, status, beverages) behind ask_coffee."""

import asyncio
import inspect
import json
import logging
import threading

from skills.coffee.control import CafeMachine
from common.conf_manager import cfg
from common.llm_client import clean_tool_name, extract_json, llm

logger = logging.getLogger(__name__)

cafe_machine = CafeMachine(
    config_path=cfg.get("coffee.config", "~/.config/aioecam.json"),
    region=cfg.get("coffee.region", "eu"),
)

BEVERAGES = frozenset({
    "americano", "caffe_latte", "cappuccino", "cappuccino_mix",
    "cappuccino_plus", "coffee", "cortado", "doppio_plus",
    "double_espresso", "espresso", "espresso_macchiato",
    "espresso_soul", "flat_white", "hot_milk", "hot_water",
    "latte_macchiato", "long_coffee",
})

MILK = frozenset({
    "caffe_latte", "cappuccino", "cappuccino_mix", "cappuccino_plus",
    "cortado", "espresso_macchiato", "espresso_soul", "flat_white",
    "hot_milk", "latte_macchiato",
})

_DROP = {
    "un", "une", "le", "la", "les", "des", "du", "the", "a", "an",
    "please", "s'il", "te", "plait", "plaît", "svp", "merci",
}
_CALL_LOCK = threading.Lock()


def _normalize(name: str) -> str:
    tokens = [t.strip(".,!?;:'\"") for t in name.lower().replace("-", "_").split()]
    return "_".join(t for t in tokens if t and t not in _DROP)


def _call(factory):
    with _CALL_LOCK:
        try:
            result = asyncio.run(factory())
            return str(result)
        except RuntimeError as e:
            return f"ERROR (async loop detected): {e}"
        except Exception as e:
            return f"ERROR: {type(e).__name__}: {e}"


def _report(label: str, res) -> str:
    text = str(res)
    if cfg.debug:
        logger.info(f"Tool called: {label}\n{text[:600]}")
        return f"Tool called: {label}\n{text}"
    return text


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

    return cfg.agents.coffee_router.replace(
        "{{TOOLS}}",
        json.dumps(tools, indent=2, ensure_ascii=False, default=str),
    )


def _resolve_coffee(request_str: str) -> dict:
    """
    Resolve the request without executing it.
    Return {"function": "<module>.<name>", "args": {...}} or {"error": "..."}.
    """
    res = llm.call(
        _build_tools_prompt(),
        request_str,
        model=cfg.common.llm_gateway.model.mcp,
    )
    decision = extract_json(res.get("content", ""))
    if not isinstance(decision, dict):
        return {"error": f"LLM returned invalid JSON: {res.get('content', '')[:200]}"}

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


def ask_coffee(request_str: str, debug: bool = False) -> str:
    """Brew coffee or control the coffee machine now (any drink, on/off, stop, status, list) — not for general coffee questions."""
    resolved = _resolve_coffee(request_str)

    if "error" in resolved:
        return resolved["error"]

    func_ref = resolved["function"]
    name = func_ref.rsplit(".", 1)[-1]
    func = globals().get(name)
    if not callable(func):
        return f"ERROR: unknown tool '{name}'"

    args = resolved.get("args") or {}

    if debug:
        return f"Tool called: {name} {args}".rstrip()

    result = func(**args)
    return result if isinstance(result, str) else json.dumps(result, default=str)


def power_on() -> str:
    """Wake up the coffee machine (from standby)."""
    return _call(cafe_machine.power_on)


def power_off() -> str:
    """Put the coffee machine on standby."""
    return _call(cafe_machine.power_off)


def stop_brew() -> str:
    """Stop the beverage currently being brewed."""
    return _call(cafe_machine.stop)


def get_status() -> str:
    """Return the current state of the coffee machine."""
    return _call(cafe_machine.status)


def list_beverages() -> str:
    """List the beverage names the machine can brew."""
    return ", ".join(BEVERAGES)


def brew_beverage(beverage: str) -> str:
    """
    Brew a beverage by name.

    Args:
        beverage: One of: americano, caffe_latte, cappuccino, cappuccino_mix,
            cappuccino_plus, coffee, cortado, doppio_plus, double_espresso,
            espresso, espresso_macchiato, espresso_soul, flat_white, hot_milk,
            hot_water, latte_macchiato, long_coffee.
    """
    name = (beverage or "").lower().replace(" ", "_")
    if name not in BEVERAGES:
        return f"ERROR: unknown beverage '{beverage}'"
    return str(_call(lambda: cafe_machine.brew(name)))


TEST_CASES = [
    # ("Turn on the coffee machine",     "power_on"),
    # ("Allume la cafetière",            "power_on"),
    # ("Turn off the coffee machine",    "power_off"),
    # ("Mets la machine en veille",      "power_off"),
    # ("Stop the brew",                  "stop_brew"),
    # ("What is the machine status?",    "get_status"),
    # ("List all available beverages",   "list_beverages"),
    # ("Make me a cappuccino",           "brew_beverage"),
    # ("Je veux un espresso",            "brew_beverage"),
    # ("Brew a double espresso",         "brew_beverage"),
    # ("A filter coffee please",         "brew_beverage"),
    # ("Un café filtre s'il te plaît",   "brew_beverage"),
    # ("An americano",                   "brew_beverage"),
    ("A pizza margherita",             None),
]


def _short(name):
    """'__main__.power_on' -> 'power_on' ; None -> None"""
    if isinstance(name, str):
        return name.rsplit(".", 1)[-1]
    return name


def TU_coffee():
    results = []
    failures = []
    passed = failed = 0

    for label, expected in TEST_CASES:
        try:
            resolved = _resolve_coffee(label)
        except Exception:
            logger.exception("_resolve_coffee crashed")
            failed += 1
            line = f"✗ {label!r:45} -> crash"
            failures.append(f"  - {label!r}: crash")
            results.append(line)
            logger.info(line)
            continue

        raw_got = resolved.get("function")
        got = _short(raw_got)
        exp = _short(expected)
        args = resolved.get("args", {})
        reason = resolved.get("error", "")

        if got == exp:
            passed += 1
            detail = f"{got} {args}" if got else f"null ({reason})"
            line = f"✓ {label!r:45} -> {detail}"
        else:
            failed += 1
            detail = f"got={got!r} expected={exp!r}"
            if args:
                detail += f" args={args}"
            if reason:
                detail += f" ({reason})"
            line = f"✗ {label!r:45} -> {detail}"
            failures.append(f"  - {label!r}: {detail}")

        results.append(line)
        logger.info(line)

    summary = f"\n{passed} passed, {failed} failed"
    results.append(summary)
    logger.info(summary)

    if failures:
        recap = "FAILED:\n" + "\n".join(failures)
        results.append(recap)
        logger.info(recap)

    return "\n".join(results)

if __name__ == "__main__":
    # TU_coffee()
    print(ask_coffee('Fait moi un cappuccino'))

    # print((get_status()))
