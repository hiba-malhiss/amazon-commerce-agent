from pydantic import BaseModel, ConfigDict, Field


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: int = Field(description="The number of the document the quote is taken from.")
    quote: str = Field(description="The exact sentence from that document, copied verbatim.")


class DocumentResponse(BaseModel):
    """A reply answered from documents, with the sentences it is grounded in. Code checks each
    citation's document exists and its quote is really in it (citations.py); a reply with no
    valid citation is not shown (abstain)."""

    model_config = ConfigDict(extra="forbid")
    reply: str = Field(description="The reply to the user, as Markdown.")
    citations: list[Citation] = Field(
        default_factory=list,
        description="One per claim you make from a document. Empty if nothing in them answers it.",
    )
