# Design decisions

The reasoning behind the agent's design: what it does, why, and what was tried first. The
[README](../README.md) has the overview and how to run it.

## How one message flows

![How one message flows: from the UI through understanding, resolving and the tools to one reply](images/message-flow.png)

<sub>Source: [`images/message-flow.mmd`](images/message-flow.mmd) (Mermaid).</sub>

## Configuration model

Tools, parameters, integrations, entities and knowledge bases are configuration, checked
against each other at startup (`validate_config()`), so adding a tool means adding config,
not code.

![The configuration model: tools, integrations, entities, parameters and knowledge bases](images/configuration-model.png)

<sub>Source: [`images/configuration-model.mmd`](images/configuration-model.mmd) (Mermaid).</sub>

## Key designs

- **Entity references.** Results are shown as stable numbered cards. Understanding may only
  reference *visible* cards (the schema constrains it to the shown references); code then
  verifies the pick and fills the tool's id from it. The model does the fuzzy reading; code
  guards the facts.
- **Configuration‑driven tools.** Tools, parameters, integrations, entities and knowledge
  bases are declared in `app/configurations/`. A `validate_config()` runs at startup so a bad
  combination fails fast instead of mid‑conversation. Prompts stay domain‑general; the
  domain text (the agent's objective) lives in config and is injected.
- **RAG knowledge base.** Uploaded documents are chunked structure‑aware (Markdown headings,
  and PDF headings recovered from font size), embedded, and stored in pgvector. Indexing runs
  in a **Celery** worker; the document's status (`indexing → chunking → embedding → ready`,
  or `failed`/`retrying`) streams to the UI live over a WebSocket.
- **Deterministic where the LLM isn't reliable.** When a prompt‑only approach proved flaky
  (e.g. ranking a broad keyword by price surfaced cheap accessories), the fix was moved to
  config/code rather than more prompting — see *Decisions and what was tried first* below.

## Decisions and what was tried first

- **Trust the LLM for reading, code for facts.** Entity references are the clearest example:
  the model picks from the visible cards, code validates and fills the id. The same instinct
  shows up in the respond guard (never state product facts without an outcome).
- **Keep prompts domain‑general.** The agent's objective text is config (`configurations/agent.py`)
  and injected into the prompts, so the prompts don't hard‑code "Amazon" or specific policies.
- **Sorted search is checked, not trusted.** Sorting a broad keyword by price on the provider
  side returns cheap accessories (a $3 "TV sticker" for "cheapest tv"), and prompt‑only fixes
  proved unreliable. So a search that used a parameter listed in its integration's
  `results_check.drop_on_retry` (the sort) goes through **check_results**: one small LLM call
  says which titles are the item asked for. With too few matches, the search runs again
  without those parameters (the user's price limits stay), and the reply is told the order
  was dropped, so it says "the cheapest of these results", never of everything. A local
  cross‑encoder was tried first: it scored "tv" against TV stickers as high as against TVs.
- **Background indexing with a real queue.** Uploads hand off to Celery (survives restarts,
  retries transient failures with backoff) instead of in‑process background tasks; progress
  streams to the UI over Redis pub/sub + WebSocket.
- **Grounding over explanation.** The agent never explains or guesses *why* results look a
  certain way, and never claims a product is unavailable from a single search page — it says
  what the results are and offers to search again.

- **Limits sized from the limits that bound them.** The reply's token budget is computed from
  the request limit × the largest result (a product's reviews, capped by `cap()`) + history,
  so a valid turn never hits it; over the request limit, the first items run and the reply
  names the rest.

## Why a custom chunker

We chose a custom chunker because we wanted more control over structure-aware chunking,
specifically:

1. **section_path** — keeps the heading hierarchy, e.g. `Returns > Electronics > Warranty`.
2. **Merge small sections** — merges small related sections instead of storing tiny chunks.
3. **PDF page ranges** — keeps `page_start` and `page_end` for each chunk, so every answer's
   source is traceable.
4. **Custom splitting rules** — controls token limits and how a document is split.
