"""Normalized request, response, and health types for model providers."""

from dataclasses import dataclass
from typing import Literal


MessageRole = Literal["system", "user", "assistant"]
_MESSAGE_ROLES = {"system", "user", "assistant"}


@dataclass(frozen=True)
class Message:
    role: MessageRole
    content: str

    def __post_init__(self) -> None:
        if not isinstance(self.role, str) or self.role not in _MESSAGE_ROLES:
            raise ValueError("Message role must be system, user, or assistant.")
        if not isinstance(self.content, str) or not self.content.strip():
            raise ValueError("Message content must not be empty.")


@dataclass(frozen=True)
class GenerationRequest:
    messages: tuple[Message, ...]
    model: str
    system_prompt: str | None = None
    context: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.messages, tuple) or not self.messages:
            raise ValueError("Generation request must contain at least one message.")
        if any(not isinstance(message, Message) for message in self.messages):
            raise ValueError("Generation request messages must be Message instances.")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("Model identifier must not be blank.")
        if self.system_prompt is not None and not isinstance(self.system_prompt, str):
            raise ValueError("System prompt must be a string or None.")
        if self.context is not None and not isinstance(self.context, str):
            raise ValueError("Context must be a string or None.")


@dataclass(frozen=True)
class UsageMetadata:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class GenerationResponse:
    content: str
    provider_name: str
    model_name: str
    usage: UsageMetadata | None = None


@dataclass(frozen=True)
class ProviderHealth:
    provider_name: str
    available: bool
    model_name: str
    model_available: bool
