# Amazon Commerce Agent

A conversational shopping assistant built on **LangGraph**. It understands a user's
message, decides which tools to run (product search, product details, store‑policy Q&A),
executes them — in parallel when it can — and composes one grounded reply. Results are shown
as numbered cards the user can refer back to ("the second one", "the Sony one").

**Stack:** FastAPI · LangGraph · SQLAlchemy (async) · Postgres + pgvector · Redis + Celery ·
Haystack / PyMuPDF / tiktoken · OpenAI · SearchAPI.io — React 19 + Vite + Ant Design.

**Live demo:** https://amazon-commerce-agent.kindwave-5b361be8.northeurope.azurecontainerapps.io
(a demo with limited usage; the first load can take ~30s while it wakes up). The **Events**
panel on the right shows every step the agent takes for each message.

---

## Architecture

The agent is a graph. One user message flows through it like this:

![The agent graph: one message from understanding to the reply](docs/images/agent-graph.png)

<sub>Source: [`docs/images/agent-graph.mmd`](docs/images/agent-graph.mmd) (Mermaid), rendered with mermaid-cli.</sub>

- **understand** — turns the message into structured *requests* (tool + parameters), using
  conversation history, recent requests, and the currently visible result cards. Returns no
  request for a pure question/greeting.
- **request_resolver** — resolves each request: inherits a follow‑up's parameters, fills
  parameters from referenced cards, and asks for clarification when a reference is ambiguous
  or a place isn't on screen. It also skips a request identical to the last successful one
  ("?", "yes please" with nothing offered), and runs at most `MAX_REQUESTS_PER_TURN`
  (the rest are named in the reply).
- **tool_workflow** (a subgraph, run per request, up to `MAX_PARALLEL_TOOLS` at once) —
  `params_check` validates required parameters, then routes to:
  - **api_call** — REST integrations (Amazon product search / details / reviews via
    SearchAPI.io); a sorted search then goes through **check_results**, which can route back
    to `api_call` once without the sort (see [design decisions](docs/design-decisions.md)),
  - **rag_search** — retrieval over a knowledge base (store policies), then **rerank**,
  - **missing_info** — asks the user for the missing parameters.
- **general_dialogue** — a turn with no request (greeting, thanks, a question about the cards
  on screen, out of scope): its guidelines come from config.
- **collect** — gathers outcomes, builds the numbered cards (shared fairly when one message
  runs several searches), and updates the entities the user can reference next turn.
- **respond** — composes one reply grounded in the outcomes. With no outcomes it uses a
  focused prompt that never fabricates product/store facts.

Every node streams **trace events** (and the prompts it sent) over a WebSocket for the UI's
Events/Reasoning panel, and the whole trace is persisted per interaction for debugging.

### Design in brief

- **The LLM reads, code decides.** The model interprets the message; code resolves which card
  the user means, fills ids from stored results, and validates every pick.
- **Configuration-driven tools**, validated at startup, with domain-general prompts.
- **Grounded answers**: policy replies cite the source text or say it isn't covered, and a
  sorted search that returns accessories is checked and retried.

Diagrams and the full reasoning: [`docs/design-decisions.md`](docs/design-decisions.md).

---

## Project layout

```
backend/
  app/
    agent/            LangGraph graph, nodes, prompts, schemas
    configurations/   tools, parameters, integrations, entities, knowledge bases (+ validator)
    conversations/    threads, interactions, messages (router → service → repositories)
    knowledge_base/   upload API, chunking pipeline, indexing, retrieval
    traces/           per‑interaction trace persistence
    worker/           Celery app (background indexing)
    llm/              OpenAI client wrapper
    core/             settings
    database/         async engine, sessions, checkpointer
  migrations/         Alembic
  scripts/dev.sh      run the worker + API together
  evals/              LangSmith eval sets (understanding, references, …)
frontend/
  src/                React app (chat, cards, events/reasoning view, knowledge base page)
docker-compose.yml    Postgres (pgvector) + Redis
```

Everything goes through **router → service → repository**; nodes never touch the DB directly.

---

## Getting started

### Prerequisites
- Python ≥ 3.13 and [uv](https://docs.astral.sh/uv/)
- Node 18+
- Docker (for Postgres + Redis)
- API keys: OpenAI, and SearchAPI.io (for product search)

### 1. Infrastructure
```bash
docker compose up -d        # Postgres (pgvector) + Redis
```

### 2. Backend
```bash
cd backend
cp .env.example .env        # fill OPENAI_API_KEY and SEARCHAPI_API_KEY
uv sync                     # install dependencies
uv run alembic upgrade head # create tables
./scripts/dev.sh            # starts the Celery worker AND the API together
```
`scripts/dev.sh` runs the indexing worker in the background and the API on
`http://127.0.0.1:8000` (Ctrl‑C stops both). The worker is required for knowledge‑base
uploads to finish indexing; `/health` reports `indexing_worker: up/down`.

### 3. Frontend
```bash
cd frontend
npm install
npm run dev                 # Vite dev server, proxies the API + WebSockets
```

---

## Configuration

All settings live in `backend/.env` (see `.env.example` for the full annotated list). The
essentials:

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Understanding (structured output) and the reply |
| `SEARCHAPI_API_KEY` | Amazon product search / details |
| `DATABASE_URL` | LangGraph checkpointer (psycopg) |
| `SQLALCHEMY_DATABASE_URL` | App data + Alembic (psycopg 3 driver) |
| `REDIS_URL` | Celery job queue + live document updates |
| `LLM_MODEL` | default `gpt-4.1-mini` |
| `LANGSMITH_API_KEY` | required to run the evals in `evals/` |
| `MAX_MESSAGES_PER_THREAD`, `MAX_MESSAGES_PER_DAY` | demo limits (0 = none, the local default) |
| `KNOWLEDGE_BASE_WRITES` | `false` makes documents read‑only (no Redis or worker needed) |

`core/settings.py` is the one place configuration is read (it loads `.env` once). Product prices
are in **USD**, the only currency supported for now: a budget in another currency is searched
as that amount in USD, and the reply says so.

Context/token budgets and limits (history size, cards per reply, parallel tools, upload size)
are all tunable — see `.env.example`.

---

## Testing and evaluation

- **Unit and regression tests** (`backend/tests/test_*.py`, ~120, offline): each file's
  docstring starts with the ISSUE it guards against, so the suite doubles as a record of the
  bugs found and how they were fixed.
  ```bash
  cd backend && uv run python -m pytest
  ```
- **Replays** (`backend/tests/replay_*.py`): scripts that drive the running app over its
  WebSocket with real conversations and check each turn, including `replay_human.py`, where
  an LLM plays a shopper with a random persona. They call OpenAI and SearchAPI.io.
- **Evals** (`backend/evals/`, LangSmith): Understanding (message → requests) and
  entity‑reference resolution, run several times per case since the model varies.
  ```bash
  cd backend
  uv run python -m evals.understanding.run
  uv run python -m evals.references.run
  ```

---

## Deployment

The app runs as **one Docker image** (`Dockerfile`: the built frontend served by FastAPI) on
**Azure Container Apps**, with Azure PostgreSQL (pgvector). Every secret lives in **Azure Key
Vault** and is read by the app through its managed identity, so no secret is in the image, the
repo or the app's configuration. Steps, settings and day‑to‑day operations:
[`docs/deploy-azure.md`](docs/deploy-azure.md).

---

## Known limitations

- **Product‑search relevance** is the provider's keyword match; unsorted broad terms can still
  return accessories (only sorted searches are checked, see [design decisions](docs/design-decisions.md)). When a sorted
  search is retried, its results keep the provider's relevance order, not price order.
- **Meta‑questions** like "why am I not seeing TVs?" route inconsistently (no tool answers
  them) — handled by the grounding guard so they never hallucinate, but not by true intent
  understanding.
- **No accounts.** The public demo has no login: every visitor sees the same thread list.
  Documents are read‑only there and messages are capped per conversation and per day, but
  the knowledge‑base upload/delete API has no auth of its own when writes are on (keep that
  local).
- **References in long conversations.** When the model quotes an earlier message instead of
  the user's latest words ("it" after "the second one"), code doesn't accept its pick and asks
  which item is meant. It fails safe (never the wrong product), at the cost of an extra turn.
- **USD only**, and a reply that lists two searches' results restarts its counting for the
  second group (the cards themselves stay numbered in order).
- **Cold start**: with zero minimum replicas (to stay free), the first visit after idle takes
  ~30s.
