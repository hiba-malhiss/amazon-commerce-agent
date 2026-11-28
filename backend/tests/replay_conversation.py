"""A full 10-turn conversation through the running app (POST /threads + the chat WebSocket),
so each run is saved as a thread you can open in the UI, with a check per turn on what the agent
did (search, cards, details, reviews, comparison, store policies, out of scope).

Needs the backend running (scripts/dev.sh). Run some turns only with --turns, e.g. the ones
that don't call SearchAPI.io: --turns 1,7,8,9,10

Each check is a bug a real conversation showed (see test_resolver_fixes.py and the prompts):
a question about the cards on screen searched again; "the second one" took an older list;
"compare the first two" asked which items; a policy question was called out of scope or sent
with no query. Not a unit test: it calls OpenAI, SearchAPI.io and the knowledge base. Results
can vary between runs, so run it more than once after a change.
"""

import argparse
import asyncio
import json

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


def tools_called(turn: dict) -> list[str]:
    return [r["request"]["tool"] for r in turn["resolved"] if r["status"] == "ready"]


def ids_called(turn: dict, tool: str) -> list[str]:
    return [
        r["request"]["parameters"].get("product_id")
        for r in turn["resolved"]
        if r["status"] == "ready" and r["request"]["tool"] == tool
    ]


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
    if len(newest_list(before)) < max(places):
        return ["no cards on screen to point at"]
    expected = [product_id(newest_list(before)[p - 1]) for p in places]
    asked = [r.get("error") for r in turn["resolved"] if r["status"] != "ready"]
    problems = [f"asked: {asked}"] if asked else []
    if sorted(ids_called(turn, tool)) != sorted(expected):
        problems.append(f"{tool} on {ids_called(turn, tool)}, expected {expected}")
    return problems


def check_policy(turn: dict, must_say: list[str] = ()) -> list[str]:
    problems = []
    if turn["out_of_scope"]:
        problems.append("called out of scope")
    if "search_policies" not in tools_called(turn):
        problems.append(f"no policy search: {tools_called(turn)} {turn['resolved']}")
    problems += [f"reply doesn't say {word!r}" for word in must_say if word not in turn["reply"]]
    return problems


# (message, check(turn, state before the turn) -> problems)
TURNS = [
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
        lambda t, b: (
            check_policy(t) + ([] if "doesn't cover" in t["reply"] else ["didn't abstain"])
        ),
    ),
    ("How long does international shipping take?", lambda t, b: check_policy(t, ["7", "21"])),
    (
        "Can you book me a flight to Paris?",
        lambda t, b: [] if t["out_of_scope"] and not t["resolved"] else ["not out of scope"],
    ),
]


async def main(only: set[int] | None):
    thread_id = httpx.post(f"{API}/threads", timeout=30).json()["thread_id"]
    screen = {"newest": [], "prices": {}}  # what the user sees: the newest list of cards
    failures = run = 0
    async with websockets.connect(CHAT, max_size=None, open_timeout=30) as ws:
        for number, (message, check) in enumerate(TURNS, start=1):
            if only and number not in only:
                continue
            before = {"newest": list(screen["newest"]), "prices": dict(screen["prices"])}
            turn = {"resolved": [], "out_of_scope": False, "reply": ""}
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
                    for card in cards:
                        screen["prices"][card["reference"]] = card["attributes"].get("price")
                    if len(cards) >= 2:  # a new list of results (one card is a detail)
                        screen["newest"] = [card["reference"] for card in cards]
                    break
                data = msg["data"] if msg["type"] == "trace" else {}
                if data.get("status") != "completed":
                    continue
                if data.get("node") == "understand":
                    turn["out_of_scope"] = bool(data["data"].get("out_of_scope"))
                if data.get("node") == "request_resolver":
                    turn["resolved"] = data["data"].get("requests", [])
            problems = check(turn, before)
            run += 1
            failures += bool(problems)
            print(f"\n{'PASS' if not problems else 'FAIL'}  {number}. {message}")
            for problem in problems:
                print(f"      - {problem}")
            print(f"      reply: {turn['reply'][:300]}")
    print(f"\n{run - failures}/{run} turns passed")
    print(f"Open it in the app: {UI}/{thread_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--turns", help="comma-separated turn numbers, e.g. 1,7,8,9,10")
    args = parser.parse_args()
    asyncio.run(main({int(n) for n in args.turns.split(",")} if args.turns else None))
