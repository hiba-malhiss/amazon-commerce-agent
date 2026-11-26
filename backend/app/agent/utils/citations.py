"""Verify a reply's citations against the documents it was given.

Cite-or-abstain: the response model must quote the exact sentence each document-derived
claim comes from. Here we confirm that quote is really in the cited document — a fabricated
or paraphrased quote is dropped. If nothing survives, the reply is not grounded and the
caller abstains instead of showing it.
"""

import re
import unicodedata

# A quote shorter than this is too generic to count as grounding (e.g. a single word).
MIN_QUOTE_CHARS = 15


def _normalize(text: str) -> str:
    """Casefold, unify compatibility forms, and collapse whitespace, so a quote matches its
    source despite spacing or case differences from the model."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s+", " ", folded).strip()


def citation_supported(document: int, quote: str, documents: list[dict]) -> bool:
    """True when `quote` really appears in the document numbered `document`."""
    source = next((d for d in documents if d.get("number") == document), None)
    if source is None:
        return False
    needle = _normalize(quote)
    if len(needle) < MIN_QUOTE_CHARS:
        return False
    return needle in _normalize(str(source.get("text", "")))


def valid_citations(citations: list, documents: list[dict]) -> list:
    """The citations whose quote is really in their cited document."""
    return [c for c in citations if citation_supported(c.document, c.quote, documents)]
