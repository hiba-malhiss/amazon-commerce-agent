# Security
#### What it already does:
- Read-only tools. It can only search and fetch details, so a prompt injection can't cause any action.
- Tools come only from config: an unknown tool fails in params_check.
- Required parameters are checked before any API call.
- References are validated in code: only visible products, the quote must be in the message, and the product id comes from stored data, never from the LLM.
- Limits: message length, at most 5 requests per turn, token budgets per prompt.
- External data is passed to the reply as "data, not instructions".
- Safe UI markdown: no raw HTML is rendered.
- No secrets in prompts. API keys stay in .env, which isn't tracked in git.

#### Missing:
- capping and cleaning API text before the reply sees it
- rate limiting per user or IP & Auth

---

# Evaluation

#### What it already has:
- one LangSmith eval: 8 one-turn Understanding cases, graded per field

#### Missing:
- unit tests (the old ones were deleted)
- Understanding cases with references and follow-ups
- multi-turn conversations with a fake SearchApi
- adversarial cases (injection in product titles, odd input)
- an LLM judge for reply quality

---

# Monitoring

#### What it already has:
- structured events per node, with statuses (started / completed / failnts panel
- the exact system prompts sent each turn, in the Prompts panel
- API call details: URL, parameters, status code, duration
- outcomes per request: success / missing_info / needs_clarification /
- conversations saved in Postgres (threads, messages, cards, checkpoint

#### Missing:
- traces stored and searchable (LangSmith tracing)
- metrics and alerts (outcome counts, error rate, latency, tokens and c
- a sampled LLM judge on real replies
- 👍/👎 feedback

---

## Development Guide

### 1. Validate the Project

Run the following commands to check code quality, formatting, and application configuration.

```bash
# Check code quality
uv run ruff check .

# Format code
uv run ruff format .

# Validate application configuration
uv run python -c "from app.config.validator import validate_config; validate_config(); print('Configuration valid!')"
```

### 2. Run Tests

Run the configuration tests using pytest:

```bash
uv run python -m pytest tests/test_config.py -v
```

### 3. Lint and Format

Automatically fix linting issues and format the code:

```bash
# Fix linting issues
uv run ruff check . --fix

# Format code
uv run ruff format .
```

### 4. Run the Backend Locally

#### Step 1: Navigate to the Project Directory

```bash
cd ~/Desktop/amazon-commerce-agent
```

#### Step 2: Start PostgreSQL

Make sure Docker is running, then start the PostgreSQL service:

```bash
docker compose up -d postgres
```

#### Step 3: Apply Database Migrations

Navigate to the backend directory and apply the latest Alembic migrations:

```bash
cd backend
.venv/bin/alembic upgrade head
```

#### Step 4: Start the Backend Server

Start the FastAPI application with automatic reload enabled:

```bash
./scripts/dev.sh
```

The backend will be available at:

- **API:** http://127.0.0.1:8000
- **Swagger UI:** http://127.0.0.1:8000/docs
- **ReDoc:** http://127.0.0.1:8000/redoc

### Quick Start

Once dependencies and configuration are set up, use these commands to start the backend:

```bash
cd ~/Desktop/amazon-commerce-agent

# Start PostgreSQL
docker compose up -d postgres

# Apply migrations
cd backend
.venv/bin/alembic upgrade head

# Start FastAPI
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

---

# Entity references & card display — issues faced and fixes

### Approach (how it works)

A turn flows `understand → request_resolver → tool_workflow → collect → respond`.
Two ideas keep "which result did the user mean?" honest:

- **Deterministic cards.** Application code (`numbered_cards`) selects and orders the cards
  the user sees, capped by config (`max_cards_per_reply`). The response LLM only *describes*
  them — it never chooses or reorders what is displayed.
- **Grounded references.** The Understanding LLM maps the user's words to visible results,
  then **code** (`check_references`) validates that the reference is real and the quote is
  the user's own words — the model can't invent a reference. The product id always comes
  from stored data, never the LLM.

### Issues we hit and how we fixed them

1. **Cards and the reply disagreed on order.** A search returned an off-topic result
   (a monitor for a TV query) as card #1; the reply dropped it from its prose but the card
   stayed, so "the first option" was ambiguous (card #1 ≠ first named in text).
   *Fix:* cards are selected/ordered deterministically by `numbered_cards` and the reply is
   told to describe results in card order; `collect`/`service` show exactly those cards.
   (We deliberately did **not** add relevance filtering yet — evaluate first.)

2. **"The first option" resolved to an older results list.** With several lists on screen,
   a bare position was read against the wrong one.
   *Fix:* `visible_briefs` feeds Understanding newest-list-first, numbered from 1, and the
   prompt states a bare position counts within the most recent list.

3. **"Compare it to the third option" showed only one card.** The model resolved "it"
   correctly but quoted the product's *name* (or an invented "the first option") instead of
   "it", so `check_references` rejected it with "Which item do you mean?" → that request
   returned no entity → one card.
   *Fix:* `check_references` now accepts a quote that **names the referenced visible result**
   (`quote_names_references`), and the name-ambiguity check (rule 3) only runs for quotes
   taken from the user's own message. Both requests resolve → both cards show. The displayed
   cards are the successful outcomes' entities, combined by `numbered_cards`.

4. **Language-specific stopwords.** `quote_names_references` first filtered English filler
   words, which breaks for other languages.
   *Fix:* it now compares the quote's words to the result's label words and accepts when at
   least half overlap — no hard-coded word list, so it works in any language.

5. **Prompts were commerce/Amazon-specific.** To reuse the agent for other companies, the
   domain now lives only in config (`AGENT_OBJECTIVE`); the Understanding and response
   prompts use generic wording ("results"/"items", not "products"/"TVs"/brand names).

6. **RAG answers invented from topically-near chunks.** A chunk about the topic (e.g.
   "charged when the order ships") could be stretched into a confident but unstated policy
   ("orders cannot be cancelled after shipping"). A cosine threshold can't separate
   answerable from not-answerable (measured — the score ranges overlap).
   *Fix (cite-or-abstain):* for document (RAG) answers, the response returns `{reply,
   citations}` and must quote the exact sentence behind each claim; code
   (`citations.py`) verifies each quote is really in its chunk, and a reply with no valid
   citation is replaced by an abstain message. The prompt also tells it to answer only
   what a sentence states and say "not covered" otherwise. Measured: answerable questions
   stay grounded; "cancel after it ships" / "price match" now abstain in prose instead of
   fabricating. The citation check is the safety net for a fabricated quote.
   *Limit:* this catches fabricated quotes, not a real sentence stretched too far — a
   relevance grader (extra LLM call) would add that; not added yet.

7. **A real quote approved a reply with an uncited claim.** "Can I cancel an order after it
   ships?" returned "you cannot cancel" (no citation) next to a real returns quote, and one
   valid citation let the whole reply through. Tried and dropped: one quote per sentence
   (dropping a sentence could change the meaning), the model saying `INSUFFICIENT_INFO` itself
   (it didn't admit it for related text), and `{answer, quote}` (one quote still approved
   everything).
   *Fix:* a **rerank node** after `rag_search` (local cross-encoder, FastEmbed
   `ms-marco-MiniLM-L-6-v2`): it scores each question–chunk pair, keeps the best
   `rerank_top_k`, and labels each **high/low** (`rerank_threshold` 0.5), as HIGH/LOW
   score labels. The reply (gpt-4.1) sees the label: a low chunk is used only when it states
   the answer itself. The citation check stays as the last guard.
   *First version, replaced:* a hard cut at 0.9 dropped answerable questions whose wording
   differs from the policy's ("headphones" vs "Electronics" 0.31, "package lost" vs "Lost in
   transit" 0.34). No threshold separated them from related-only ones ("cancel before it
   ships" 0.96), and a bigger local reranker (`bge-reranker-base`) wasn't better and was 9×
   slower. With labels, both are answered and "cancel after it ships" still isn't invented.

8. **The query example leaked into searches.** The `query` parameter's description said
   "('return window for opened headphones' …)" and the model searched "…opened headphones" for
   "How long do I have to return something?".
   *Fix:* the description now says to use the user's own words and add context only when
   the message refers back, never details the conversation doesn't contain.

9. **Reviews had no API of their own.** SearchAPI.io has no reviews engine, but the
   `amazon_product` engine returns Amazon's review summary (`ai_summary`), topic counts and
   sometimes a few reviews.
   *Fix:* a `product_reviews` tool mapped like any result (an entity mapping), with
   `show_as_cards=False`: it reaches the reply as "details", not as a numbered card. API text
   is capped (600 characters, 8 items, `json_values.cap`) before any prompt sees it.

10. **The reply overstated reviews and ended with offers.** One review became "many find…",
    and replies ended with "If you want, I can…". Prompt rules alone didn't hold with
    gpt-4.1-mini (3 attempts, incl. a reminder next to the data).
    *Fix:* explicit rules (say how common a point is the way the data does; never end with an
    offer; never append the source text) and **gpt-4.1 for the reply step only**
    (`RESPOND_LLM_MODEL`; each step has its own model). Single-review claims are
    rarer now, not gone.

11. **The reply rule named reviews.** It mentioned `customers_say`, stars and reviews, so it
    wouldn't fit another agent's config.
    *Fix:* one general rule for "details" (more information about a result: prefer summaries
    and counts, a list can be a sample, say when something isn't available); the meaning of
    each field comes from its config description.

12. **A policy question was sent with no query**, so the agent asked "which item or country?"
    for "How long does international shipping take?".
    *Fix:* `with_default_query` in the resolver: a document search with no query searches
    the user's question. (A filter keeping only the tool's own parameters was tried and
    reverted: a later follow-up may need the inherited ones.)

13. **"The second one" was still read against an older list** sometimes (see 2).
    *Fix:* only the newest list has numbers (`visible_briefs`); older cards are reachable by
    name only, so a place can't land in an older list.

14. **"Which one is the cheapest?" searched again**, replacing the list on screen and claiming
    "the cheapest available".
    *Fix:* Understanding makes no request for a question answered from the visible results'
    details, and the reply receives the newest list (`visible_results`) on turns with no
    results: "the cheapest of these".

15. **A policy question was called out of scope** ("return policy for headphones").
    *Fix:* the `search_policies` tool description (config) now covers cancellation,
    international shipping and policies for a product type.

16. **References quoted words the user didn't write.** gpt-4.1-mini rewrote "the first two"
    as "the first one" / "the second one", and "it" as "the second one", so
    `check_references` refused valid references ("Which item do you mean?").
    *Fix:* references **by place** are numbers (`reference_positions`) that code resolves in
    the newest list (`cards_at`), as entity indices: no word check, a number not in
    the list is dropped, and several places become one request each
    (`one_request_per_position`). References by name or pronoun keep the word check.

17. **"Which previous request do you mean?"** The model named a `source_request_id` that
    doesn't exist.
    *Fix:* `card_source`: every card records the request that returned it, so a missing or
    wrong source is taken from the card.

18. **Two rules disagreed:** "present options as a bullet list" overrode "never list the
    cards". *Fix:* the bullet rule excludes the cards (still not fully followed, see below).

19. **A turn with no request showed no tool in the trace** ("Thanks!", "which one is the
    cheapest?", out of scope), so it wasn't clear what handled it, and its rules were
    hard-coded in the reply prompt.
    *Fix:* a turn with no request runs a `general_dialogue` step.
    Understanding never chooses it. It shows in the trace as a tool with its reason
    (`no_request`, `visible_results`, `out_of_scope`), and its guidelines
    (`GENERAL_DIALOGUE_GUIDELINES`, config) are added to the reply prompt. A question that needs
    a field the results don't show still asks for `product_details`; "the cheapest" doesn't
    call any tool.

20. **Policy questions were still called out of scope** ("can I cancel an order after it
    ships?"). *Cause:* the schema's example for `out_of_scope_reason` was "return policy
    question: no tool for store policies", written before `search_policies` existed, and the
    eval dataset expected the same. *Fix:* the example is now a truly unsupported task
    (flight booking), and the eval has three policy cases expecting `search_policies`
    (20/20 runs pass; the `rag` replay passes 8/8).

21. **Vague requests** ("I need a gift for my dad") were called out of scope. *Fix:* the
    `product_name` description (config) says a need, a person or an occasion is not a product
    name; Understanding makes the request without a required value it can't tell, and a task a
    tool does stays in scope when the user describes a need. `params_check` then asks for it
    (existing `missing_info` flow); the reply gets the missing parameters' descriptions and
    suggests a few kinds that fit the need. The answer ("Headphones") searches, keeping the
    context ("options that could make a great gift for your dad").

### Still open (evaluate before fixing)

- **Search relevance.** Off-topic results (a monitor for "TV") still appear as cards; we only
  fixed the card/text consistency, not retrieval quality.
- **Low-relevance chunks now reach the reply** (labelled): the reply model and the citation
  check decide. Measured on 8 questions, twice; a larger question set would show whether the
  reply ever stretches a low chunk into an unstated answer.
- **gpt-4.1-mini for Understanding** varies between runs: "it" (the word check sometimes
  refuses it), half-supported messages ("book a flight and show me laptops" → nothing), the
  same position twice for "the first two", and a policy question late in a long
  conversation ("cancel after it ships?" after 7 shopping turns) still called out of scope
  in 3 of 5 runs (alone, in the `rag` replay and in the eval it passes). A rule "read every
  tool's description before out of scope" was tried and didn't help.
- **The reply still lists search results as bullets** sometimes, against the prompt.
- **SearchAPI.io sometimes returns results without prices** (seen once).

### Where it's enforced

- `app/agent/utils/entities.py` — `numbered_cards`, `visible_briefs`
- `app/agent/utils/references.py` — `check_references`, `quote_names_references`
- `app/agent/utils/citations.py` — `citation_supported`, `valid_citations`
- `app/agent/schemas/response.py` — `DocumentResponse` (reply + citations)
- `app/agent/prompts/understanding.py`, `app/agent/prompts/generate_response.py`
- `app/agent/nodes/rerank.py`, `app/knowledge_base/services/reranking.py` — the rerank step
- `app/agent/nodes/request_resolver.py` — `with_default_query`, `cards_at`,
  `one_request_per_position`, `card_source`
- `app/agent/utils/entities.py` — `detail_entities` (results not shown as cards)
- `app/agent/utils/json_values.py` — `cap` (API text limits)
- `app/agent/nodes/general_dialogue.py`, `routing.dispatch_requests` — the general dialogue;
  `app/configurations/agent.py` — `GENERAL_DIALOGUE_GUIDELINES`
- `app/configurations/` — `amazon_product_reviews`, the `product_reviews` entity and tool,
  `search_policies` description, `policies_rag` rerank settings
- `app/core/settings.py` — `UNDERSTAND_LLM_MODEL`, `RESPOND_LLM_MODEL` (a model per step)
- Regression tests: `tests/test_card_selection.py`, `tests/test_references.py`,
  `tests/test_citations.py`, `tests/test_rerank.py`, `tests/test_product_reviews.py`,
  `tests/test_resolver_fixes.py`
- Test conversations through the app (each saved as a thread): `tests/replay_conversation.py`
  (shopping, policies, references, mixed); also `replay_rerank.py`, `replay_reviews.py`,
  `replay_citations.py`
