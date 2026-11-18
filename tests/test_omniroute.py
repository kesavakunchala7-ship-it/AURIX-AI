"""Tests for the provider-neutral OmniRoute foundation."""

import pytest
import requests

from app.config import OLLAMA_MODEL
from app.services import ollama_client
from app.services.omniroute.ollama_provider import OllamaProvider
from app.services.omniroute.provider import (
    ProviderCapacityError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.omniroute.router import OmniRoute, router
from app.services.omniroute.types import (
    GenerationRequest,
    GenerationResponse,
    Message,
    ProviderHealth,
)


def test_omniroute_uses_ollama_as_configured_default() -> None:
    assert router.default_provider == "ollama"


def test_ollama_adapter_delegates_prompt_and_normalizes_response(monkeypatch) -> None:
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Generated answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)
    request = GenerationRequest(
        messages=(Message(role="user", content="Original prompt"),),
        model=OLLAMA_MODEL,
    )

    response = OllamaProvider().generate(request)

    assert captured["prompt"] == "Original prompt"
    assert response == GenerationResponse(
        content="Generated answer",
        provider_name="ollama",
        model_name=OLLAMA_MODEL,
    )
    assert response.usage is None


def test_ollama_adapter_respects_requested_model(monkeypatch) -> None:
    captured = {}

    def fake_generate(prompt: str, *, model: str | None = None) -> str:
        captured["prompt"] = prompt
        captured["model"] = model
        return "Generated answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)
    request = GenerationRequest(
        messages=(Message(role="user", content="Original prompt"),),
        model="qwen2.5:7b",
    )

    response = OllamaProvider().generate(request)

    assert captured == {"prompt": "Original prompt", "model": "qwen2.5:7b"}
    assert response.model_name == "qwen2.5:7b"


def test_ollama_client_uses_optional_model_and_preserves_default(monkeypatch) -> None:
    calls = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"message": {"content": "Answer"}}

    def fake_post(url: str, *, json: dict, timeout: float):
        calls.append((json["model"], timeout))
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)

    assert ollama_client.generate_answer("Default") == "Answer"
    assert ollama_client.generate_answer("Requested", model="custom:model") == "Answer"
    assert calls == [
        (OLLAMA_MODEL, ollama_client.OLLAMA_TIMEOUT_SECONDS),
        ("custom:model", ollama_client.OLLAMA_TIMEOUT_SECONDS),
    ]


def test_ollama_client_preserves_structured_message_roles(monkeypatch) -> None:
    captured = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"message": {"content": "Answer"}}

    def fake_post(url: str, *, json: dict, timeout: float):
        captured.update(json)
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)
    messages = [
        {"role": "system", "content": "Follow app instructions."},
        {"role": "user", "content": "Earlier question"},
        {"role": "assistant", "content": "Earlier answer"},
        {"role": "user", "content": "Current question"},
    ]

    assert ollama_client.generate_answer(messages) == "Answer"
    assert captured["messages"] == messages


def test_ollama_adapter_includes_optional_context_and_system_prompt(monkeypatch) -> None:
    captured = {}

    def fake_generate(messages: list[dict[str, str]]) -> str:
        captured["messages"] = messages
        return "Answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)

    OllamaProvider().generate(
        GenerationRequest(
            messages=(Message(role="user", content="Question"),),
            model=OLLAMA_MODEL,
            system_prompt="Be concise.",
            context="Relevant facts.",
        )
    )

    assert captured["messages"] == [
        {"role": "system", "content": "Be concise."},
        {
            "role": "user",
            "content": "Additional context:\nRelevant facts.\n\nUser message:\nQuestion",
        },
    ]


def test_ollama_adapter_preserves_chronological_messages_and_appends_context(
    monkeypatch,
) -> None:
    captured = {}

    def fake_generate(messages: list[dict[str, str]]) -> str:
        captured["messages"] = messages
        return "Answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)

    OllamaProvider().generate(
        GenerationRequest(
            messages=(
                Message(role="user", content="Earlier question"),
                Message(role="assistant", content="Earlier answer"),
                Message(role="user", content="Current question"),
            ),
            model=OLLAMA_MODEL,
            system_prompt="Be concise.",
            context="Relevant facts.",
        )
    )

    assert captured["messages"] == [
        {"role": "system", "content": "Be concise."},
        {"role": "user", "content": "Earlier question"},
        {"role": "assistant", "content": "Earlier answer"},
        {
            "role": "user",
            "content": "Additional context:\nRelevant facts.\n\n"
            "User message:\nCurrent question",
        },
    ]


def test_ollama_adapter_normalizes_provider_failure(monkeypatch) -> None:
    def fail(prompt: str) -> str:
        raise ollama_client.OllamaUnavailableError

    monkeypatch.setattr(ollama_client, "generate_answer", fail)

    with pytest.raises(ProviderUnavailableError):
        OllamaProvider().generate(
            GenerationRequest(
                messages=(Message(role="user", content="Hello"),),
                model=OLLAMA_MODEL,
            )
        )


def test_router_does_not_fall_back_after_provider_failure() -> None:
    calls = []

    class FailingProvider:
        name = "primary"

        def generate(self, request):
            calls.append("primary")
            raise ProviderUnavailableError

        def check_health(self):
            return ProviderHealth("primary", False, "model", False)

    class BackupProvider:
        name = "backup"

        def generate(self, request):
            calls.append("backup")
            return GenerationResponse("unexpected", "backup", "model")

        def check_health(self):
            return ProviderHealth("backup", True, "model", True)

    route = OmniRoute(
        providers={"primary": FailingProvider(), "backup": BackupProvider()},
        default_provider="primary",
    )

    with pytest.raises(ProviderUnavailableError):
        route.generate(
            GenerationRequest(
                messages=(Message(role="user", content="Hello"),),
                model="model",
            )
        )

    assert calls == ["primary"]


def test_omniroute_rejects_unconfigured_default_provider() -> None:
    with pytest.raises(ValueError, match="Unknown OmniRoute provider"):
        OmniRoute(providers={"ollama": OllamaProvider()}, default_provider="cloud")


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Message(role="tool", content="result"),
        lambda: Message(role="user", content="  "),
        lambda: GenerationRequest(messages=(), model="model"),
        lambda: GenerationRequest(
            messages=(Message(role="user", content="hello"),), model=" "
        ),
    ],
)
def test_normalized_types_reject_invalid_values(factory) -> None:
    with pytest.raises(ValueError):
        factory()


def test_normalized_types_accept_valid_request() -> None:
    request = GenerationRequest(
        messages=(Message(role="user", content="Question"),),
        model="qwen2.5:1.5b-instruct",
        system_prompt="Be concise.",
        context="Relevant facts.",
    )

    assert request.model == "qwen2.5:1.5b-instruct"


def test_router_rejects_generation_when_at_concurrency_limit() -> None:
    from threading import Event, Thread

    started = Event()
    release = Event()
    responses = []

    class BlockingProvider:
        name = "blocking"

        def generate(self, request):
            started.set()
            if not release.wait(timeout=3):
                raise TimeoutError("test provider was not released")
            return GenerationResponse("answer", self.name, request.model)

        def check_health(self):
            return ProviderHealth(self.name, True, "model", True)

    request = GenerationRequest(
        messages=(Message(role="user", content="Question"),), model="model"
    )
    route = OmniRoute(
        providers={"blocking": BlockingProvider()},
        default_provider="blocking",
        max_concurrent_generations=1,
    )
    worker = Thread(target=lambda: responses.append(route.generate(request)))
    worker.start()
    try:
        assert started.wait(timeout=3)
        with pytest.raises(ProviderCapacityError):
            route.generate(request)
    finally:
        release.set()
        worker.join(timeout=3)

    assert not worker.is_alive()
    assert responses == [GenerationResponse("answer", "blocking", "model")]
    assert route.generate(request) == GenerationResponse("answer", "blocking", "model")


@pytest.mark.parametrize(
    "failure",
    [ProviderTimeoutError, ProviderUnavailableError, RuntimeError],
)
def test_router_releases_generation_slot_after_provider_failure(failure) -> None:
    class FailsOnceProvider:
        name = "fails-once"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            if self.calls == 1:
                raise failure
            return GenerationResponse("answer", self.name, request.model)

        def check_health(self):
            return ProviderHealth(self.name, True, "model", True)

    provider = FailsOnceProvider()
    route = OmniRoute(
        providers={provider.name: provider},
        default_provider=provider.name,
        max_concurrent_generations=1,
    )
    request = GenerationRequest(
        messages=(Message(role="user", content="Question"),), model="model"
    )

    with pytest.raises(failure):
        route.generate(request)

    assert route.generate(request).content == "answer"
