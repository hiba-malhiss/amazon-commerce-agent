"""Run the real agent graph on a 2-turn conversation: a product search, then a question about
one card's reviews. Prints the tool chosen, what the reviews data held, and the reply. Not a
unit test: it calls SearchAPI.io and OpenAI."""

import asyncio
import json
import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph

TURNS = [
    "Find wireless noise cancelling headphones",
    "What do people complain about with the first one?",
    "And what about the Bose ones?",
]


async def main():
    graph = build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    for message in TURNS:
        print(f"\n>>> {message}")
        reply = None
        async for event in graph.astream(
            {"messages": [HumanMessage(content=message)]},
            config=config,
            stream_mode=["custom", "values"],
            version="v2",
            subgraphs=True,
        ):
            if event["type"] == "values" and not event["ns"]:
                messages = event["data"].get("messages") or []
                reply = messages[-1].content if messages else None
                continue
            data = event["data"]
            node, status, payload = data.get("node"), data.get("status"), data.get("data") or {}
            if node == "understand" and status == "completed":
                requests = [(r["tool"], r["parameters"]) for r in payload.get("requests", [])]
                print("  understand:", json.dumps(requests)[:300])
            if node == "api_call" and status in ("completed", "failed"):
                entities = payload.get("entities") or []
                reviews = [e for e in entities if e.get("entity_code") == "product_reviews"]
                if reviews:
                    found = reviews[0]["attributes"]
                    summary = (found.get("customers_say") or "")[:120]
                    print(f"  reviews: {(found.get('product_name') or '')[:60]}")
                    print(f"    rating {found.get('rating')} from {found.get('review_count')}")
                    print(f"    customers_say: {summary}")
                    print(
                        f"    aspects: {[a.get('name') for a in found.get('review_aspects') or []]}"
                    )
                elif status == "failed":
                    print("  api_call failed:", payload.get("error"))
        print(f"  reply: {(reply or '')[:700]}")


asyncio.run(main())
