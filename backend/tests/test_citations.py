"""Regression tests for cite-or-abstain verification (`citations.py`).

ISSUE: a RAG answer could be built from chunks that are about the topic but don't actually
answer it (e.g. "can I cancel after it ships?"), producing a confident fabricated policy.
The response model must now quote the sentence each claim comes from, and this code checks
that quote is really in the cited document — a fabricated/paraphrased quote is dropped, and
with no valid citation the caller abstains.
"""

from app.agent.utils.citations import citation_supported, valid_citations

DOCS = [
    {"number": 1, "text": "Most items can be returned within 30 days of delivery for a refund."},
    {
        "number": 2,
        "text": "We accept Visa, Mastercard, and PayPal. You are charged when the order ships.",
    },
]


class Cite:
    """Stand-in for a schema Citation (only .document and .quote are read)."""

    def __init__(self, document: int, quote: str):
        self.document = document
        self.quote = quote


# A quote copied verbatim from its document is supported.
def test_verbatim_quote_is_supported():
    assert citation_supported(1, "returned within 30 days of delivery", DOCS)


# A fabricated claim that is not in the document is rejected (the core guard).
def test_fabricated_quote_is_rejected():
    assert not citation_supported(1, "orders cannot be cancelled after they ship", DOCS)


# A quote that exists, but in a different document than cited, is rejected.
def test_quote_from_wrong_document_is_rejected():
    assert not citation_supported(2, "returned within 30 days of delivery", DOCS)


# A document number that wasn't given (the schema doesn't limit it, so code must).
def test_citation_to_a_missing_document_is_rejected():
    assert not citation_supported(99, "returned within 30 days of delivery", DOCS)


# Case/whitespace differences from the model don't break a real match.
def test_match_ignores_case_and_whitespace():
    assert citation_supported(2, "VISA,  Mastercard,   and PayPal", DOCS)


# A too-short quote is too generic to count as grounding.
def test_too_short_quote_is_rejected():
    assert not citation_supported(1, "refund", DOCS)


# valid_citations keeps only the supported ones — an answer with none left must abstain.
def test_valid_citations_filters_and_abstain_signal():
    citations = [
        Cite(1, "returned within 30 days of delivery"),  # real
        Cite(1, "we also price match any competitor"),  # fabricated
    ]
    kept = valid_citations(citations, DOCS)
    assert [c.quote for c in kept] == ["returned within 30 days of delivery"]

    only_fabricated = [Cite(1, "we also price match any competitor")]
    assert valid_citations(only_fabricated, DOCS) == []  # -> caller abstains
