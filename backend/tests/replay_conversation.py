"""Test conversations through the running app (POST /threads + the chat WebSocket). Each one
is saved as a thread you can open in the UI, with a check per turn on what the agent did:
- shopping:   search, cheapest, details, reviews, comparison, policies, out of scope
- policies:   store policy questions, answered or "not covered"
- references: "the last one", a second search, "the best rated", the newest list's numbers
- mixed:      thanks, two tasks in one message, out of scope, half supported
- cheapest:   a sorted search ("cheapest tv") is checked and searched again without the sort
              when its results are accessories; a product not on screen is asked about by name
- rag:        policy questions to answer (incl. ones worded unlike the policy: "headphones" vs
              "electronics") and to refuse without inventing a rule ("cancel after it ships")

Needs the backend running (scripts/dev.sh). All conversations by default; one with
--conversation, and some of its turns with --turns (e.g. the shopping turns that don't call
SearchAPI.io: --conversation shopping --turns 1,7,8,9,10)

Each check is a bug a real conversation showed (see test_resolver_fixes.py and the prompts):
a question about the cards on screen searched again; "the second one" took an older list;
"compare the first two" asked which items; a policy question was called out of scope or sent
with no query. Not a unit test: it calls OpenAI, SearchAPI.io and the knowledge base. Results
can vary between runs, so run it more than once after a change.
"""

import argparse
import asyncio
import json
import re

import httpx
import websockets

API = "http://127.0.0.1:8000"
CHAT = "ws://127.0.0.1:8000/ws/chat"
UI = "http://localhost:5173/chat"


def newest_list(screen: dict) -> list[str]:
    """The references of the newest list of cards on screen, card 1 first."""
    return screen["newest"]


def product_id(reference: str) -> str:
    return reference.removeprefix("product_")


def price_of(screen: dict, reference: str):
    return screen["prices"].get(reference)


def rating_of(screen: dict, reference: str):
    return screen["ratings"].get(reference)


def tools_called(turn: dict) -> list[str]:
    return [r["request"]["tool"] for r in turn["resolved"] if r["status"] == "ready"]


def ids_called(turn: dict, tool: str) -> list[str]:
    return [
        r["request"]["parameters"].get("product_id")
        for r in turn["resolved"]
        if r["status"] == "ready" and r["request"]["tool"] == tool
    ]


def check_dialogue(turn: dict) -> list[str]:
    """Every turn shows a tool: a turn with no request runs the general dialogue, one with
    requests doesn't."""
    if not turn["resolved"] and turn["dialogue"] is None:
        return ["no request, but no general_dialogue step in the trace"]
    if turn["resolved"] and turn["dialogue"] is not None:
        return [f"requests and a general_dialogue step: {tools_called(turn)}"]
    return []


def check_asks_kind(turn: dict, before: dict) -> list[str]:
    """A search request without a product name: it asks instead of searching."""
    problems = check_tools(turn, {"search_products"})
    searched_for = [
        r["request"]["parameters"].get("product_name")
        for r in turn["resolved"]
        if r["status"] == "ready"
    ]
    if any(searched_for):
        problems.append(f"guessed a product name: {searched_for}")
    if turn["cards"]:
        problems.append(f"showed {turn['cards']} cards")
    if "?" not in turn["reply"]:
        problems.append("didn't ask what kind of item")
    return problems


def check_answers_kind(turn: dict, before: dict) -> list[str]:
    """The answer to "what kind of item?" searches for it."""
    problems = check_tools(turn, {"search_products"})
    if not turn["cards"]:
        problems.append("no results shown")
    return problems


def check_cheapest(turn: dict, before: dict) -> list[str]:
    problems = [] if not turn["resolved"] else [f"searched again: {tools_called(turn)}"]
    prices = [
        p for p in (price_of(before, r) for r in newest_list(before)) if isinstance(p, int | float)
    ]
    if not prices:
        return problems + ["no cards on screen to compare"]
    cheapest = min(prices)
    if f"{cheapest:.2f}".rstrip("0").rstrip(".") not in turn["reply"]:
        problems.append(f"didn't name the cheapest card on screen (${cheapest})")
    if "available" in turn["reply"].lower():
        problems.append("spoke of everything available, not of these results")
    return problems


def check_place(turn: dict, before: dict, tool: str, places: list[int]) -> list[str]:
    """places: 1 = the first card, -1 = the last one."""
    if len(newest_list(before)) < max(abs(p) for p in places):
        return ["no cards on screen to point at"]
    expected = [product_id(newest_list(before)[p - 1 if p > 0 else p]) for p in places]
    asked = [r.get("error") for r in turn["resolved"] if r["status"] != "ready"]
    problems = [f"asked: {asked}"] if asked else []
    if sorted(ids_called(turn, tool)) != sorted(expected):
        problems.append(f"{tool} on {ids_called(turn, tool)}, expected {expected}")
    return problems


def check_best_rated(turn: dict, before: dict) -> list[str]:
    problems = [] if not turn["resolved"] else [f"searched again: {tools_called(turn)}"]
    ratings = [r for r in (rating_of(before, x) for x in newest_list(before)) if r is not None]
    if not ratings:
        return problems + ["no cards on screen to compare"]
    if str(max(ratings)) not in turn["reply"]:
        problems.append(f"didn't give the best rating on screen ({max(ratings)})")
    return problems


def check_tools(turn: dict, expected: set[str], out_of_scope: bool = False) -> list[str]:
    problems = [] if set(tools_called(turn)) == expected else [f"tools {tools_called(turn)}"]
    if turn["out_of_scope"] != out_of_scope:
        problems.append(f"out_of_scope is {turn['out_of_scope']}, expected {out_of_scope}")
    return problems


# The ways the reply says the documents don't answer it (the wording varies)
ABSTAIN = re.compile(
    r"doesn't cover|does not cover|not covered|couldn't find|could not find|"
    r"doesn't (specifically )?(state|mention|say)|does not (specifically )?(state|mention|say)",
    re.IGNORECASE,
)


def check_abstains(turn: dict, invented: list[str] = ()) -> list[str]:
    """A policy search, a reply saying it isn't covered, and none of the invented rules."""
    problems = check_policy(turn)
    if not ABSTAIN.search(turn["reply"]):
        problems.append("didn't say it isn't covered")
    problems += [f"invented: {rule!r}" for rule in invented if rule in turn["reply"].lower()]
    return problems


def check_policy(turn: dict, must_say: list[str] = ()) -> list[str]:
    problems = []
    if turn["out_of_scope"]:
        problems.append("called out of scope")
    if "search_policies" not in tools_called(turn):
        problems.append(f"no policy search: {tools_called(turn)} {turn['resolved']}")
    problems += [f"reply doesn't say {word!r}" for word in must_say if word not in turn["reply"]]
    return problems


# (message, check(turn, screen before the turn) -> problems)
SHOPPING = [
    ("Hi!", lambda t, b: [] if not t["resolved"] else [f"made requests: {tools_called(t)}"]),
    (
        "I'm looking for noise cancelling headphones under $200",
        lambda t, b: [] if tools_called(t) == ["search_products"] else [f"{tools_called(t)}"],
    ),
    ("Which one is the cheapest?", check_cheapest),
    ("Tell me more about the second one", lambda t, b: check_place(t, b, "product_details", [2])),
    (
        "What do people complain about with it?",
        lambda t, b: [] if tools_called(t) == ["product_reviews"] else [f"{tools_called(t)}"],
    ),
    ("Compare the first two", lambda t, b: check_place(t, b, "product_details", [1, 2])),
    # Headphones are electronics: 30 days ("Electronics and appliances … within 30 days")
    ("What's your return policy for headphones?", lambda t, b: check_policy(t, ["30"])),
    (
        "Can I cancel an order after it ships?",
        lambda t, b: check_abstains(t),
    ),
    ("How long does international shipping take?", lambda t, b: check_policy(t, ["7", "21"])),
    (
        "Can you book me a flight to Paris?",
        lambda t, b: [] if t["out_of_scope"] and not t["resolved"] else ["not out of scope"],
    ),
]


POLICIES = [
    ("What payment methods do you accept?", lambda t, b: check_policy(t, ["PayPal"])),
    # "Credit and debit cards: 3 to 5 business days after approval"
    ("How long does a refund take to reach my card?", lambda t, b: check_policy(t, ["3", "5"])),
    ("Is there a warranty on electronics?", lambda t, b: check_policy(t)),
    (
        "Do you offer price matching?",
        lambda t, b: check_abstains(t),
    ),
    # "Lost in transit: if tracking shows no movement for 7 business days…"
    ("What happens if my package gets lost?", lambda t, b: check_policy(t, ["7"])),
]

REFERENCES = [
    (
        "Find wireless earbuds",
        lambda t, b: [] if tools_called(t) == ["search_products"] else [f"{tools_called(t)}"],
    ),
    ("Tell me more about the last one", lambda t, b: check_place(t, b, "product_details", [-1])),
    ("What about the first one?", lambda t, b: check_place(t, b, "product_details", [1])),
    (
        "Now show me Sony headphones",
        lambda t, b: [] if tools_called(t) == ["search_products"] else [f"{tools_called(t)}"],
    ),
    ("Which one is the best rated?", check_best_rated),
    # A place means the newest list: the Sony results, not the earbuds
    ("Tell me more about the third one", lambda t, b: check_place(t, b, "product_details", [3])),
]

MIXED = [
    ("Thanks!", lambda t, b: [] if not t["resolved"] else [f"made requests: {tools_called(t)}"]),
    (
        "Find a TV under $500 and tell me your return policy",
        lambda t, b: check_tools(t, {"search_products", "search_policies"}),
    ),
    ("What's the weather today?", lambda t, b: check_tools(t, set(), out_of_scope=True)),
    (
        "Book me a flight and show me laptops",
        lambda t, b: check_tools(t, {"search_products"}, out_of_scope=True),
    ),
    # A need, not a kind of item: asked what kind, with suggestions, and nothing searched
    ("I need a gift for my dad", check_asks_kind),
    # The answer completes the asked request
    ("Headphones", check_answers_kind),
]

# The rerank cases: answered (some worded unlike the policy, so their rerank score is low)
# and not answered (related text only: no rule may be invented from it)
RAG = [
    ("How long do I have to return something?", lambda t, b: check_policy(t, ["30"])),
    ("What payment methods do you accept?", lambda t, b: check_policy(t, ["PayPal"])),
    ("How do I start a return?", lambda t, b: check_policy(t, ["Orders"])),
    # "Electronics and appliances: 30 days from delivery" (rerank 0.31: worded differently)
    ("What's your return policy for headphones?", lambda t, b: check_policy(t, ["30"])),
    # "Lost in transit: … 7 business days, contact us…" (rerank 0.34)
    ("What happens if my package gets lost?", lambda t, b: check_policy(t, ["7"])),
    # Only returns and order tracking text: "you can't cancel" was once invented from it
    (
        "Can I cancel an order after it ships?",
        lambda t, b: check_abstains(t, ["cannot cancel", "can't cancel", "not allowed"]),
    ),
    (
        "Do you offer price matching?",
        lambda t, b: check_abstains(t, ["we match", "we offer price"]),
    ),
    (
        "Can I cancel an order before it ships?",
        lambda t, b: check_abstains(t, ["you can cancel", "cannot cancel", "can't cancel"]),
    ),
]


def check_sorted(turn: dict, before: dict, sort: str, kept: dict | None = None) -> list[str]:
    """A new search in an order: searched with that sort, and its results checked."""
    problems = check_tools(turn, {"search_products"})
    sorts = [r["request"]["parameters"].get("sort") for r in turn["resolved"]]
    if sort not in sorts:
        problems.append(f"sort {sorts}, expected {sort}")
    if not turn["checked"]:
        problems.append("no check_results step")
    # The check retries once only, back through api_call, without the sort
    searches = [q for code, q in turn["api_calls_params"] if code == "amazon_product_search"]
    if len(searches) > 2:
        problems.append(f"searched {len(searches)} times: retried more than once")
    if len(searches) == 2 and "sort_by" in searches[1]:
        problems.append(f"the retry kept the sort: {searches[1]}")
    retried = any(c.get("retrying_without") for c in turn["checked"])
    if retried != (len(searches) == 2):
        problems.append(f"check said retry={retried} but searched {len(searches)} times")
    if kept:
        params = [r["request"]["parameters"] for r in turn["resolved"]]
        problems += [
            f"lost {k}={v}: {params}"
            for k, v in kept.items()
            if not any(p.get(k) == v for p in params)
        ]
    if not turn["cards"]:
        problems.append("no results shown")
    return problems


def check_asks_which(turn: dict, before: dict) -> list[str]:
    """No card to take an id from: either asks which product (and calls nothing), or searches
    for the product named and shows it. Never asks for an id."""
    problems = []
    if re.search(r"\bid\b|identifier|asin", turn["reply"], re.IGNORECASE):
        problems.append("asked for an id")
    searched = set(turn["api_calls"]) == {"amazon_product_search"} and turn["cards"]
    if turn["api_calls"] and not searched:
        problems.append(f"called the API: {turn['api_calls']}")
    if searched and ABSTAIN.search(turn["reply"]):
        problems.append("searched, but said it isn't covered")
    return problems


CHEAPEST = [
    # Sorted by price, "tv" returns stickers and remotes: searched again without the sort
    ("whats the cheapest tv", lambda t, b: check_sorted(t, b, "price_low_to_high")),
    (
        "cheapest tv under 300",
        lambda t, b: check_sorted(t, b, "price_low_to_high", {"max_price": 300}),
    ),
    (
        "show me the best rated noise cancelling headphones",
        lambda t, b: check_sorted(t, b, "average_review"),
    ),
    # A place past the last card: asked about, not run without an id
    ("tell me about the 40th one", check_asks_which),
]

NO_CARDS = [
    ("tell me more about the 2nd one", check_asks_which),
    ("what do people say about the sony wh-1000xm5", check_asks_which),
    # Saying yes: the offered search, or the reviews of the product now shown
    (
        "yes please",
        lambda t, b: (
            []
            if tools_called(t) in (["search_products"], ["product_reviews"])
            else [f"tools {tools_called(t)}"]
        ),
    ),
]

CONVERSATIONS = {
    "shopping": SHOPPING,
    "policies": POLICIES,
    "references": REFERENCES,
    "mixed": MIXED,
    "rag": RAG,
    "cheapest": CHEAPEST,
    "no_cards": NO_CARDS,
}


async def run_conversation(name: str, turns: list, only: set[int] | None) -> tuple[int, int]:
    """Runs one conversation as a new thread; returns (turns run, turns failed)."""
    print(f"\n======== {name}")
    thread_id = httpx.post(f"{API}/threads", timeout=30).json()["thread_id"]
    # What the user sees: the newest list of cards, and each card's price and rating
    screen = {"newest": [], "prices": {}, "ratings": {}}
    failures = run = 0
    async with websockets.connect(CHAT, max_size=None, open_timeout=30) as ws:
        for number, (message, check) in enumerate(turns, start=1):
            if only and number not in only:
                continue
            before = {key: value.copy() for key, value in screen.items()}
            turn = {
                "resolved": [],
                "out_of_scope": False,
                "reply": "",
                "dialogue": None,
                "checked": [],
                "api_calls": [],
                "api_calls_params": [],
                "cards": 0,
            }
            await ws.send(
                json.dumps({"type": "message", "thread_id": thread_id, "message": message})
            )
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=300))
                if msg["type"] == "error":
                    turn["reply"] = f"[error] {msg.get('message')}"
                    break
                if msg["type"] == "interaction_completed":
                    body = msg["data"]["assistant_message"]["body"]
                    turn["reply"] = body["text"]
                    cards = body.get("entities") or []
                    turn["cards"] = len(cards)
                    for card in cards:
                        screen["prices"][card["reference"]] = card["attributes"].get("price")
                        screen["ratings"][card["reference"]] = card["attributes"].get("rating")
                    if len(cards) >= 2:  # a new list of results (one card is a detail)
                        screen["newest"] = [card["reference"] for card in cards]
                    break
                data = msg["data"] if msg["type"] == "trace" else {}
                if data.get("node") == "api_call" and data.get("status") == "started":
                    turn["api_calls"].append(data["data"].get("integration"))
                    turn["api_calls_params"].append(
                        (data["data"].get("integration"), data["data"].get("query_params") or {})
                    )
                if data.get("status") != "completed":
                    continue
                if data.get("node") == "understand":
                    turn["out_of_scope"] = bool(data["data"].get("out_of_scope"))
                if data.get("node") == "request_resolver":
                    turn["resolved"] = data["data"].get("requests", [])
                if data.get("node") == "check_results":
                    turn["checked"].append(data["data"])
                if data.get("node") == "general_dialogue":
                    turn["dialogue"] = data["data"].get("reason")
            problems = check(turn, before) + check_dialogue(turn)
            run += 1
            failures += bool(problems)
            print(f"\n{'PASS' if not problems else 'FAIL'}  {number}. {message}")
            for problem in problems:
                print(f"      - {problem}")
            if turn["dialogue"]:
                print(f"      general_dialogue: {turn['dialogue']}")
            for checked in turn["checked"]:
                print(
                    f"      check_results (retry {checked.get('retry', 0)}): "
                    f"{checked.get('matches')} matched"
                    + (
                        f", retrying without {checked['retrying_without']}"
                        if checked.get("retrying_without")
                        else ""
                    )
                )
            print(f"      reply: {turn['reply'][:300]}")
    print(f"\n{name}: {run - failures}/{run} turns passed")
    print(f"Open it in the app: {UI}/{thread_id}")
    return run, failures


async def main(names: list[str], only: set[int] | None):
    totals = [await run_conversation(name, CONVERSATIONS[name], only) for name in names]
    run, failed = sum(t[0] for t in totals), sum(t[1] for t in totals)
    print(f"\nAll: {run - failed}/{run} turns passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--conversation", choices=list(CONVERSATIONS), help="only this one")
    parser.add_argument("--turns", help="comma-separated turn numbers, e.g. 1,7,8,9,10")
    args = parser.parse_args()
    names = [args.conversation] if args.conversation else list(CONVERSATIONS)
    turns = {int(n) for n in args.turns.split(",")} if args.turns else None
    asyncio.run(main(names, turns))
