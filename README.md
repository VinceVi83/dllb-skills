# Dynamic MCP Server & Skills Management

Python MCP server that discovers tools in `skills/*/service.py` and routes requests to `ask_*` functions. The supplied skills integrate calendars/tickets, Home Assistant, RATP, smart lists, messaging/tasks, anime notifications, and URL scraping. Integrations need their external services and configuration.

## Directory Structure

```text
.
├── mcp_dynamic_server.py    # Main server implementation
├── agents/                  # System prompts and templates
│   └── ask_tools_router.md   # Template for ask_* routing
├── common/                  # Shared utilities and configuration
├── tests/                   # Test suite: selftest.py (ask-router: launcher + part modes)
└── skills/                  # Skill modules
    └── <skill>/             # Individual skill directories
        └── service.py       # Skill implementation (REQUIRED)
```

## Design Philosophy

The project uses LLM calls for routing and internal tasks. The principle is simple: **the LLM makes decisions, the code executes the chosen tool.**

A single entry point should be exposed to the LLM: `call_ask`. It decides which tool to run, and the code carries out the execution.

The system is **dynamic and additive**: skills are discovered automatically at startup. To add a capability, drop a new `skills/<skill>/service.py` — no changes to the server or the router are needed. Each new skill is registered as a tool and becomes immediately available to `call_ask`.

## Architecture Overview

The system follows a modular architecture where the MCP server dynamically interacts with skill modules through a standardized interface.

```
[ mcp_dynamic_server.py ]
│
▼ Dynamically scans and imports
skills/
├── <skill_1>/
│   └── service.py
├── <skill_2>/
│   └── service.py
└── <skill_n>/
    └── service.py
```

The server acts as a **polymorphic gateway** that:

1. Scans the `skills/` directory recursively for `service.py` files (excluding `__pycache__`, `agents`, `data`, and `index_db`).
2. Imports modules dynamically using Python's `importlib`.
3. Registers public functions defined in those modules that have docstrings as MCP tools.
4. Routes requests to the selected `ask_*` function through `call_ask`.


## Requirements and installation

- Python 3.10+ is indicated by syntax; the supported range is not declared.
- Initialize the `common` Git submodule (`https://github.com/VinceVi83/conf-manager`), required by server/skill imports. The supplied archive has an empty `common/` directory.
- No dependency manifest is supplied. Source imports include `fastmcp`, `requests`, `vobject`, `thefuzz`, `pdfplumber`, `pypdfium2`, `pytesseract`, `beautifulsoup4` (`bs4`), `rapidfuzz`, `playwright`, `trafilatura`, and `Pillow` (`PIL`). The submodule may add dependencies. This is not a tested install recipe.
- Ticket OCR may need the Tesseract executable; Playwright scraping may need browser binaries. Integrations also require network access, credentials, and their external services.

Clone with the submodule, or initialize it in an existing checkout:

```sh
git clone --recurse-submodules <REPOSITORY_URL>
cd dllb-skills
git submodule update --init --recursive  # existing checkout, if needed
```

## Configuration

Complete the `config.yaml` file created in `~/Documents/Projectdir` at execution, using [`config_example.yaml`](config_example.yaml) as a reference. Replace the placeholders with your own values and never share your credentials.

## Launch and examples

Run from the project root so skill paths resolve:

```sh
python mcp_dynamic_server.py
```

The server uses SSE on `0.0.0.0:13316`. Connect an MCP client and call `call_ask` with `request_str`, for example:

```json
{"request_str":"What is the weather like right now?"}
```

`list_available_tools` lists registered tools. The source also provides these command-line modes:

```sh
python mcp_dynamic_server.py skill          # list skills with service.py
python mcp_dynamic_server.py test           # run ask-router tests
python mcp_dynamic_server.py test weather   # filter tests by skill name
python mcp_dynamic_server.py all            # run TU_* functions
```

## Extend a skill

1. Add `skills/<name>/service.py`.
2. Define public functions in that module; add docstrings to functions intended as MCP tools.
3. For routing, add an `ask_<domain>` function that accepts the request string and has a routing docstring.
4. Add required prompts/config/dependencies and source-supported placeholders to `config_example.yaml`.
5. Optionally define `TEST_CASES` (two- or three-item tuples) and/or callable `TU_*` tests.

## Tests

`tests/selftest.py` routes every `TEST_CASES` entry of `skills/*/service.py` through the ask-router
live — it replaces `python mcp_dynamic_server.py test`. It has two modes:

```sh
python tests/selftest.py            # launcher: one bar cell per service (agenda, coffee, common, weather)
python tests/selftest.py weather    # launcher filtered to one service
python tests/selftest.py --part     # the cases directly, one bar cell per case
python tests/selftest.py --list     # one service name per line
```

- The launcher wraps the shared runner (`common/tests/test_all.py`, untouched) and expands the `selftest` part into one part per service via `--list`, so its bar counts `0/n` services; every runner ends with `N/M passed` and a proper exit code.
- Run through `common/tests/test_all.py` directly, the suite stays a single part (`0/1`, fractional fill from the `[i/N]` lines).
- The `test` and `all` command-line modes still exist; `TU_*` functions run through `run_all_unit_tests` (`python mcp_dynamic_server.py all`).

## Credits and license

Copyright (c) 2026 Vincent NGUYEN. Distributed under the MIT License; see [`LICENSE`](LICENSE).
