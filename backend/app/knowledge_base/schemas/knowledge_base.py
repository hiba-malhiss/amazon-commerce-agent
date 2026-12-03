from pydantic import BaseModel


class KnowledgeBaseSummary(BaseModel):
    code: str
    name: str
    # False when uploading and deleting documents is turned off (a public demo)
    writable: bool = True
