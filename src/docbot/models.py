from pydantic import BaseModel, Field


class Source(BaseModel):
    file_id: str
    name: str
    size: int = 0
    message_id: int


class Selection(BaseModel):
    owner: int
    chat: int
    sources: list[Source]


class Job(BaseModel):
    id: str
    owner: int
    chat: int
    status_message: int
    sources: list[Source]
    action: str
    options: dict[str, str] = Field(default_factory=dict)
