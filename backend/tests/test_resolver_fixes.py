"""Fixes found by a full conversation test (see replay_conversation.py):

- A policy question came with no query, so the agent asked the user for one: a document search
  without a query searches the user's question itself.
"""

from app.agent.nodes.request_resolver import with_default_query


# Inherited parameters are kept: a later follow-up may build on them
def test_other_parameters_are_left_as_they_are():
    inherited = {"product_name": "headphones", "max_price": 200, "product_id": "B0C3HCD34R"}
    assert with_default_query("product_reviews", inherited, "Any complaints?") == inherited


def test_a_document_search_without_a_query_searches_the_question():
    question = "How long does international shipping take?"
    assert with_default_query("search_policies", {}, question) == {"query": question}


def test_a_document_search_keeps_its_own_query():
    assert with_default_query("search_policies", {"query": "shipping time"}, "q") == {
        "query": "shipping time"
    }
