from typing import Annotated
import json

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from backend.conversation import MAX_TURNS, MAX_CONTEXT_BYTES, MAX_QUERY_BYTES, MAX_ANSWER_BYTES

DocumentId = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class PreviousTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=MAX_QUERY_BYTES)
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_BYTES)
    document_ids: list[DocumentId] = Field(max_length=5)
    receipt: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def byte_limits(self):
        if (not self.query.strip() or not self.answer.strip()
                or len(self.query.encode("utf-8")) > MAX_QUERY_BYTES
                or len(self.answer.encode("utf-8")) > MAX_ANSWER_BYTES):
            raise ValueError("Conversation turn exceeds its limit.")
        return self

class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12000)
    document_ids: list[DocumentId] = Field(default_factory=list, max_length=5)
    conversation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,100}$")
    history: list[PreviousTurn] = Field(default_factory=list, max_length=MAX_TURNS)

    @model_validator(mode="after")
    def context_limits(self):
        if self.history and not self.conversation_id:
            raise ValueError("Conversation history needs an identifier.")
        dialogue = [{"query": turn.query, "answer": turn.answer} for turn in self.history]
        if len(json.dumps(dialogue, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_CONTEXT_BYTES:
            raise ValueError("Conversation history is too large.")
        return self

    @field_validator("query")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Enter a message.")
        return value
