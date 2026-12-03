# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Conversational shopping assistant: FastAPI + LangGraph backend (`backend/`, Python ≥3.13, uv), React 19 + Vite + Ant Design frontend (`frontend/`). `README.md` has the architecture overview and `docs/design-decisions.md` the design decisions; read them before larger changes.

## Commands

Infrastructure (repo root): `docker compose up -d` (Postgres with pgvector + Redis).

Backend (run from `backend/`):
```bash
uv sync
uv run alembic upgrade head
./scripts/dev.sh                      # Celery indexing worker + uvicorn API on :8000 (Ctrl-C stops both)

uv run python -m pytest               # unit tests; use `python -m` — plain `uv run pytest` can't import `app`
uv run python -m pytest tests/test_references.py::test_name -v
uv run ruff check . [--fix]           # line-length 100, rules E,F,I,UP,B
uv run ruff format .

uv run python -m evals.understanding.run   # LangSmith evals, need LANGSMITH_API_KEY
uv run python -m evals.references.run
```
`backend/notes.md` has an older dev guide; its `app.config.validator` and `tests/test_config.py` paths are out of date.

Frontend (`frontend/`): `npm run dev` (Vite proxies the REST routes, `/knowledge-bases`, and `/ws` to the backend), `npm run build` (runs `tsc -b`, the only type check). There's no frontend lint or test setup.

### Two kinds of tests
- `tests/test_*.py`: offline pytest. Many are regression tests that assert on **prompt text and config descriptions** (e.g. checking that `UNDERSTANDING_PROMPT` contains a given phrase). If you reword a prompt in `app/agent/prompts/` or a description in `app/configurations/`, update the matching test. Each file's docstring starts with the ISSUE it guards against. Follow that pattern for new regression tests.
- `tests/replay_*.py`: **not** pytest. They are scripts that drive the running app over HTTP/WebSocket and call OpenAI, SearchAPI.io and the KB. They need `./scripts/dev.sh` running. Example: `uv run python tests/replay_conversation.py --conversation shopping --turns 1,7`. Results vary because the LLM isn't deterministic, so run them more than once.

## Architecture

### Agent graph (`app/agent/`)
Main graph (`graph.py`): `understand → request_resolver → [tool_workflow × N | general_dialogue] → collect → respond`.
- `understand`: one LLM structured-output call (`schemas/understanding.py`, `prompts/understanding.py`) that turns the message into zero or more tool requests. If it fails, the graph goes straight to `respond`.
- `request_resolver`: deterministic code. It inherits follow-up params, fills ids from referenced cards, and flags ambiguity.
- `routing.dispatch_requests`: one LangGraph `Send` per ready request to `tool_workflow`. A turn with **no** requests goes to `general_dialogue`. Requests that resolved but aren't ready go straight to `collect`.
- `tool_workflow` runs the subgraph in `tool_graph.py`: `params_check → api_call(→ check_results) | rag_search(→ rerank) | missing_info`. The route depends on the tool's integration type (`RAGIntegrationConfig` → rag_search). Parallel branches write to `outcomes`, which is an `operator.add` reducer in `state.py`.
- `collect` puts outcomes back in request order and builds numbered cards plus `visible_entities`/`entities` for the next turn's references. `respond` writes the one grounded reply (`prompts/generate_response.py`).
- State persists across turns through the LangGraph Postgres checkpointer (`database/checkpointer.py`). The graph is built once at app startup in `main.py`.
- Nodes stream trace events and prompts with `get_stream_writer()`. These feed the UI's Events/Reasoning/Prompts panels and are saved per interaction (`app/traces/`).

### Configuration-driven tools (`app/configurations/`)
Tools, parameters, integrations (REST via SearchAPI.io, or RAG), entities and knowledge bases are declared as config objects and registered in each subpackage's `registry.py`. `validator.validate_config()` runs at startup and checks the cross-references. To add a tool, add the config files, register them, and the validator will reject bad combinations. Prompts are kept **domain-general**: domain wording (the agent objective, general-dialogue guidelines) lives in `configurations/agent.py` and parameter/tool descriptions, and gets injected into the prompts. Don't hard-code "Amazon" or specific policies in prompts.

### Design rules visible across the code
- **The LLM reads, code supplies facts.** Understanding can only reference *visible* cards (the schema constrains it). Code then checks the pick and takes the product id from stored entities, never from LLM output: the resolver ignores any value the model sets for an entity's `identifier_parameter`, and a place not on screen becomes a clarification. A missing id is asked as "which product" via the parameter's `missing_question`.
- If a prompt-only fix proves flaky, the project moves the fix into config or code rather than adding more prompt rules (see `docs/design-decisions.md`: a price sort returned accessories, so sorted searches are now checked and retried without the sort, by config).
- The reply never states product or store facts without a tool outcome, and never guesses *why* results look the way they do.

### Other backend modules
- `conversations/` and `knowledge_base/` follow **router → service → repository** layering. Agent nodes never touch the DB directly.
- `knowledge_base/`: upload → Celery task (`tasks.py`, `worker/celery_app.py`) → convert (PDF/text) → custom structure-aware chunker (keeps `section_path` and PDF page ranges) → embed → pgvector. Status updates stream to the UI via Redis pub/sub and a WebSocket. KB uploads only finish if the worker is running.
- Migrations: Alembic in `backend/migrations/`. Settings come from `backend/.env` (template: `.env.example`) through `app/core/settings.py`.

## Conventions
- **Write code clearly and simply.** `nodes/check_results.py` shows the style:
  - Return early for cases that don't apply, and name shared results once (`done = {"next_step": "done"}`).
  - Keep one flat path through the node. Avoid nested branches and duplicated handling per case.
  - Use a small local helper for repeated boilerplate, such as `log(status, **data)` for stream events.
  - Spell out conditions as plain boolean checks. Don't use dense comprehensions or conditional unpacking (`**({...} if x else {})`) when an `if` reads better.
  - Keep docstrings and comments short: what the code does, not the history behind it.
  - Prefer fewer, clearer lines over clever ones.
Commit messages are short, lowercase, plain-English descriptions of the behavior change (e.g. "fill a missing price from the product's details, and show it when still missing").
