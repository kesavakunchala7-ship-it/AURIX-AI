"""Validated request and response models for the API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.config import (
    MAX_CONVERSATION_TITLE_LENGTH,
    MAX_DOCUMENT_SEARCH_LENGTH,
    MAX_MEMORY_LENGTH,
    MAX_MESSAGE_LENGTH,
    MAX_NOTE_CONTENT_LENGTH,
    MAX_NOTE_TITLE_LENGTH,
    MAX_TASK_DESCRIPTION_LENGTH,
    MAX_TASK_TITLE_LENGTH,
    TASK_STATUSES,
)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    conversation_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must not be empty or whitespace only.")
        return value.strip()


class ChatResponse(BaseModel):
    answer: str
    model: str


class CalculatorRequest(BaseModel):
    expression: str = Field(min_length=1, max_length=200)

    @field_validator("expression")
    @classmethod
    def expression_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Expression must not be blank.")
        return value


class CalculatorResponse(BaseModel):
    expression: str
    result: int | float


class AppInfo(BaseModel):
    name: str
    version: str
    status: str


class HealthStatus(BaseModel):
    backend_available: bool
    ollama_available: bool
    model: str
    model_available: bool


class ConversationCreateRequest(BaseModel):
    title: str = Field(
        default="New conversation",
        min_length=1,
        max_length=MAX_CONVERSATION_TITLE_LENGTH,
    )

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Title must not be blank.")
        return value.strip()


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    created_at: str
    updated_at: str
    preview: str | None = None


class ConversationMessage(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: str


class ConversationDetail(ConversationSummary):
    messages: list[ConversationMessage]


class MemoryWriteRequest(BaseModel):
    approved: Literal[True]
    category: str = Field(default="general", min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=MAX_MEMORY_LENGTH)

    @field_validator("category", "content")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Value must not be blank.")
        return value.strip()


class MemoryResponse(BaseModel):
    id: UUID
    category: str
    content: str
    created_at: str
    updated_at: str


class NoteWriteRequest(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_NOTE_TITLE_LENGTH)
    content: str = Field(min_length=1, max_length=MAX_NOTE_CONTENT_LENGTH)

    @field_validator("title", "content")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Value must not be blank.")
        return value.strip()


class NoteResponse(BaseModel):
    id: UUID
    title: str
    content: str
    created_at: str
    updated_at: str


class TaskWriteRequest(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TASK_TITLE_LENGTH)
    description: str | None = Field(
        default=None, max_length=MAX_TASK_DESCRIPTION_LENGTH
    )
    status: str = Field(default="pending")

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Title must not be blank.")
        return value.strip()

    @field_validator("description")
    @classmethod
    def blank_description_becomes_none(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()

    @field_validator("status")
    @classmethod
    def status_must_be_allowed(cls, value: str) -> str:
        if value not in TASK_STATUSES:
            raise ValueError("Status must be pending, in_progress, or completed.")
        return value


class TaskResponse(BaseModel):
    id: UUID
    title: str
    description: str | None
    status: Literal["pending", "in_progress", "completed"]
    created_at: str
    updated_at: str


class DocumentMetadataResponse(BaseModel):
    id: UUID
    filename: str
    media_type: Literal["text/plain", "text/markdown"]
    size_bytes: int
    text_length: int
    uploaded_at: str


class DocumentSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_DOCUMENT_SEARCH_LENGTH)

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Search query must not be blank.")
        return value.strip()


class DocumentSearchResult(BaseModel):
    document_id: UUID
    filename: str
    snippet: str
