"""A realistic conversation through the running app: an LLM plays a shopper with a random
persona and goal, and writes each next message from the replies so far, the way a person would
(short messages, typos, changing their mind, "the second one", a policy question, thanks). Each
run is a new thread you can open in the UI, and every turn is checked against rules that must
always hold:
- no error and no fallback reply ("Sorry, I couldn't complete your request")
- no leaked prompt or internal names (VISIBLE RESULTS, out_of_scope, request_id, ...)
- never asks the user for an id
- every price in the reply came from a result, or from the user's own words (not checked on a
  turn answered from the policies, which have their own amounts, e.g. a shipping threshold)

Needs the backend running (scripts/dev.sh). Not a unit test: it calls OpenAI, SearchAPI.io and
the knowledge base, and every run is different. Read the transcript too: the checks only catch
what is always wrong, not every odd reply.

    uv run python tests/replay_human.py [--turns 8] [--seed 3] [--persona 2]
"""

import argparse
import asyncio
import json
import random
import re
import time

import httpx
import websockets
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

API = "http://127.0.0.1:8000"
CHAT = "ws://127.0.0.1:8000/ws/chat"
UI = "http://localhost:5173/chat"
SHOPPER_MODEL = "gpt-4.1-mini"  # plays the user; OPENAI_API_KEY comes from backend/.env

PERSONAS = [
    "a student on a tight budget who needs wireless earbuds for the gym, and types fast with typos",
    "a parent looking for a birthday gift for a 10-year-old, unsure what to buy at first",
    "someone working from home who wants a good office chair or a laptop stand, compares "
    "options and asks about returns before deciding",
    "a traveller who needs a carry-on suitcase and a power bank, asks about shipping times",
    "an Arabic speaker who writes in Arabic (sometimes mixing English product names) and "
    "wants a cheap smartwatch",
    "a picky buyer who asks for the cheapest option, then wants something better rated, then "
    "asks what reviewers complain about",
]

SHOPPER_PROMPT = """
You play a real customer using an online store's shopping assistant. You are {persona}.
You are the customer, never the assistant: you ask for what you want, you don't offer help.

Write ONLY your next message to the assistant, nothing else. Your first message says what you
are looking for. Write like a real person in a chat:
short, casual, sometimes with typos, and in your persona's language. Follow up on what the
assistant just said: point at results by their place ("the second one", "the last one") or by
name, ask about details, reviews, price or the store's policies (returns, shipping, warranty,
payment), change your mind or narrow it down, or say thanks. Don't repeat an earlier message.
This is message {turn} of about {turns}; near the end, wrap up the way a person would.
"""

LEAKS = re.compile(
    r"understanding step|visible results|request rules|available tools|out_of_scope|"
    r"visible_results|request_id|dropped_parameters|general_dialogue|reference_positions",
    re.IGNORECASE,
)
ASKS_ID = re.compile(r"\basin\b|product id|identifier")
PRICE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def prices_in(entities: list[dict]) -> set[float]:
    return {
        round(float(e["attributes"]["price"]), 2)
        for e in entities
        if isinstance((e.get("attributes") or {}).get("price"), int | float)
    }


def problems_of(turn: dict, known_prices: set[float], said: list[str]) -> list[str]:
    reply = turn["reply"]
    problems = []
    if turn["error"]:
        problems.append(f"error: {turn['error'][:120]}")
    if "couldn't complete your request" in reply:
        problems.append(f"fallback reply ({turn['respond_failed']})")
    if LEAKS.search(reply):
        problems.append(f"leaks internals: {LEAKS.search(reply).group(0)!r}")
    if ASKS_ID.search(reply) and not ASKS_ID.search(turn["message"]):
        problems.append(f"mentions an id: {ASKS_ID.search(reply).group(0)!r}")
    if "policies" in turn["calls"]:
        return problems
    user_numbers = {float(n.replace(",", "")) for text in said for n in NUMBER.findall(text)}
    for amount in PRICE.findall(reply):
        value = round(float(amount.replace(",", "")), 2)
        if value not in known_prices and value not in user_numbers:
            problems.append(f"price ${value} not from any result")
    return problems


async def next_message(
    shopper: ChatOpenAI, persona: str, history: list[str], turn: int, turns: int
) -> str:
    transcript = "\n".join(history) or "(no messages yet: start the conversation)"
    messages = [
        SystemMessage(content=SHOPPER_PROMPT.format(persona=persona, turn=turn, turns=turns)),
        HumanMessage(content=f"The conversation so far:\n{transcript}"),
    ]
    response = await shopper.ainvoke(messages)
    return str(response.content).strip().strip('"')


async def send(ws, thread_id: str, message: str) -> dict:
    turn = {"message": message, "reply": "", "error": None, "respond_failed": None}
    turn |= {"tools": [], "calls": [], "entities": [], "dialogue": None}
    started = time.perf_counter()
    await ws.send(json.dumps({"type": "message", "thread_id": thread_id, "message": message}))
    while True:
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=240))
        if msg["type"] == "error":
            turn["error"] = msg.get("message", "error")
            break
        if msg["type"] == "interaction_completed":
            body = msg["data"]["assistant_message"]["body"]
            turn["reply"] = body.get("text", "")
            turn["entities"] += body.get("entities") or []
            break
        data = msg["data"] if msg["type"] == "trace" else {}
        node, status = data.get("node"), data.get("status")
        if node == "api_call" and status == "started":
            turn["calls"].append(data["data"].get("integration", "").replace("amazon_", ""))
        if node == "api_call" and status == "completed":
            turn["entities"] += data["data"].get("entities") or []
        if node == "rag_search" and status == "started":
            turn["calls"].append("policies")
        if node == "respond" and status == "failed":
            turn["respond_failed"] = data["data"].get("error")
        if node == "request_resolver" and status == "completed":
            turn["tools"] = [
                r.get("request", {}).get("tool") or r.get("status")
                for r in data["data"].get("requests", [])
            ]
        if node == "general_dialogue" and status == "completed":
            turn["dialogue"] = data["data"].get("reason")
    turn["seconds"] = time.perf_counter() - started
    return turn


async def main(turns: int, seed: int | None, persona_index: int | None) -> None:
    rng = random.Random(seed)
    persona = PERSONAS[persona_index] if persona_index is not None else rng.choice(PERSONAS)
    load_dotenv()
    shopper = ChatOpenAI(model=SHOPPER_MODEL, temperature=1.0)
    print(f"Persona: {persona}\n")

    thread_id = httpx.post(f"{API}/threads", timeout=30).json()["thread_id"]
    history: list[str] = []
    said: list[str] = []
    known_prices: set[float] = set()
    failed = 0
    async with websockets.connect(CHAT, max_size=None, open_timeout=30) as ws:
        for number in range(1, turns + 1):
            message = await next_message(shopper, persona, history, number, turns)
            said.append(message)
            turn = await send(ws, thread_id, message)
            known_prices |= prices_in(turn["entities"])
            problems = problems_of(turn, known_prices, said)
            failed += bool(problems)

            print(f"{'PASS' if not problems else 'FAIL'}  {number}. USER: {message}")
            what = turn["calls"] or [f"no call ({turn['dialogue'] or ', '.join(turn['tools'])})"]
            print(f"      [{', '.join(what)} · {turn['seconds']:.1f}s]")
            for problem in problems:
                print(f"      - {problem}")
            print(f"      AGENT: {(turn['reply'] or turn['error'] or '').strip()[:500]}\n")

            history += [f"You: {message}", f"Assistant: {turn['reply'][:1200]}"]

    print(f"{turns - failed}/{turns} turns passed")
    print(f"Open it in the app: {UI}/{thread_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--turns", type=int, default=8)
    parser.add_argument("--seed", type=int, default=None, help="pick the same persona again")
    parser.add_argument("--persona", type=int, choices=range(len(PERSONAS)), default=None)
    args = parser.parse_args()
    asyncio.run(main(args.turns, args.seed, args.persona))
