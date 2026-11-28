"""Run the real agent graph (with the real reranker and model) on policy questions, and print
the rerank decision and the reply the user sees. Not a unit test: it calls the DB and OpenAI."""

import asyncio
import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph

ANSWERABLE = [
    "How long do I have to return something?",
    "What payment methods do you accept?",
    "How do I start a return?",
    # The policy says "Electronics" and "Lost in transit": weak rerank scores, but the answer
    "What's your return policy for headphones?",
    "What happens if my package gets lost?",
]
NOT_ANSWERABLE = [
    "Can I cancel an order after it ships?",
    "Do you offer price matching?",
    "Can I cancel an order before it ships?",
]


async def ask(graph, question: str):
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    rerank, reply = None, None
    async for event in graph.astream(
        {"messages": [HumanMessage(content=question)]},
        config=config,
        stream_mode=["custom", "values"],
        version="v2",
        subgraphs=True,
    ):
        if event["type"] == "custom" and event["data"].get("node") == "rerank":
            if event["data"].get("status") == "completed":
                rerank = event["data"]["data"]
        if event["type"] == "values" and not event["ns"]:
            messages = event["data"].get("messages") or []
            reply = messages[-1].content if messages else None
    return rerank, reply


async def main():
    graph = build_graph(InMemorySaver())
    for title, questions in [("ANSWERABLE", ANSWERABLE), ("NOT ANSWERABLE", NOT_ANSWERABLE)]:
        print(f"\n=== {title}")
        for question in questions:
            rerank, reply = await ask(graph, question)
            if rerank:
                labels = [f"{c['rerank_score']:.2f} {c['relevance']}" for c in rerank["chunks"][:3]]
                print(f"\n{question}\n  rerank: {', '.join(labels)}")
            else:
                print(f"\n{question}\n  rerank: didn't run")
            print(f"  shown: {(reply or '')[:300]}")


asyncio.run(main())
