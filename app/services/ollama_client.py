"""Small HTTP client for Ollama's local API."""

from typing import Any

import requests

from app.config import (
    OLLAMA_BASE_URL,
    OLLAMA_CONTEXT_TOKENS,
    OLLAMA_MODEL,
    OLLAMA_OUTPUT_TOKENS,
    OLLAMA_TIMEOUT_SECONDS,
)


class OllamaUnavailableError(Exception):
    """Raised when the local Ollama service cannot be reached."""


class OllamaTimeoutError(Exception):
    """Raised when Ollama does not respond before the configured timeout."""


class OllamaResponseError(Exception):
    """Raised when Ollama returns an unusable response."""


def _request_timeout() -> float:
    return OLLAMA_TIMEOUT_SECONDS


def check_ollama() -> bool:
    """Return whether Ollama's local tags endpoint is reachable."""
    try:
        response = requests.get(
            f"{OLLAMA_BASE_URL}/api/tags", timeout=_request_timeout()
        )
        response.raise_for_status()
        return True
    except requests.RequestException:
        return False


def check_model() -> bool:
    """Return whether the configured model is present in Ollama."""
    try:
        response = requests.get(
            f"{OLLAMA_BASE_URL}/api/tags", timeout=_request_timeout()
        )
        response.raise_for_status()
        payload: Any = response.json()
    except (requests.RequestException, ValueError):
        return False

    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return False
    return any(
        isinstance(model, dict)
        and model.get("name") in {OLLAMA_MODEL, f"{OLLAMA_MODEL}:latest"}
        for model in models
    )


def generate_answer(
    message: str | list[dict[str, str]], *, model: str | None = None
) -> str:
    """Send a chat message to the selected or configured model and return its answer."""
    selected_model = OLLAMA_MODEL if model is None else model
    messages = (
        [{"role": "user", "content": message}]
        if isinstance(message, str)
        else message
    )
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": selected_model,
                "messages": messages,
                "stream": False,
                "options": {
                    "num_ctx": OLLAMA_CONTEXT_TOKENS,
                    "num_predict": OLLAMA_OUTPUT_TOKENS,
                },
            },
            timeout=_request_timeout(),
        )
        response.raise_for_status()
        payload: Any = response.json()
    except requests.Timeout as exc:
        raise OllamaTimeoutError from exc
    except requests.ConnectionError as exc:
        raise OllamaUnavailableError from exc
    except (requests.RequestException, ValueError) as exc:
        raise OllamaResponseError from exc

    message_data = payload.get("message") if isinstance(payload, dict) else None
    answer = message_data.get("content") if isinstance(message_data, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise OllamaResponseError
    return answer.strip()