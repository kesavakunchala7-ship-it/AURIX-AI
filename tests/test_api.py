"""API tests that do not require Ollama to be installed."""

import sqlite3
from uuid import UUID

import pytest
import requests
from fastapi.testclient import TestClient

from app import config
from app.api import routes as api_routes
from app.main import app
from app.services import database, documents, ollama_client, omniroute
from app.services.omniroute.provider import ProviderCapacityError, ProviderUnavailableError
from app.services.omniroute.types import GenerationResponse, Message

client = TestClient(app)


class FakeResponse:
    def __init__(self, payload: object, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self) -> object:
        return self.payload


def test_root_returns_application_info() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["name"] == "AURIX AI"
    assert response.json()["status"] == "running"


def test_chat_ui_and_static_javascript_are_served() -> None:
    page = client.get("/chat-ui")
    script = client.get("/static/app.js")

    assert page.status_code == 200
    assert "AURIX AI" in page.text
    assert script.status_code == 200
    assert "JSON.stringify({ message, conversation_id: activeChatId })" in script.text
    assert "loadMemories();" in script.text


def test_health_reports_ollama_and_model(monkeypatch) -> None:
    monkeypatch.setattr(ollama_client, "check_ollama", lambda: True)
    monkeypatch.setattr(ollama_client, "check_model", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert set(response.json()) == {
        "backend_available",
        "ollama_available",
        "model",
        "model_available",
    }
    assert response.json()["backend_available"] is True
    assert response.json()["ollama_available"] is True
    assert response.json()["model_available"] is True


def test_health_reports_unavailable_ollama(monkeypatch) -> None:
    monkeypatch.setattr(ollama_client, "check_ollama", lambda: False)
    monkeypatch.setattr(
        ollama_client,
        "check_model",
        lambda: (_ for _ in ()).throw(AssertionError("should not check model")),
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["ollama_available"] is False
    assert response.json()["model_available"] is False


def test_chat_returns_model_answer(monkeypatch) -> None:
    monkeypatch.setattr(ollama_client, "generate_answer", lambda message: "Hello!")

    response = client.post("/chat", json={"message": "Hi"})

    assert response.status_code == 200
    assert set(response.json()) == {"answer", "model"}
    assert response.json()["answer"] == "Hello!"
    assert response.json()["model"] == ollama_client.OLLAMA_MODEL


def _capture_generation(monkeypatch):
    captured = []

    def generate(request):
        captured.append(request)
        return GenerationResponse("Answer", "ollama", request.model)

    monkeypatch.setattr(omniroute.router, "generate", generate)
    return captured


def test_chat_with_empty_conversation_starts_with_only_current_message(monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "First turn", "conversation_id": conversation_id},
    )

    assert response.status_code == 200
    assert captured[0].messages == (Message(role="user", content="First turn"),)


def test_chat_includes_recent_history_in_chronological_role_order(monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    database.save_message_pair(
        UUID(conversation_id), "First question", "First answer"
    )
    database.save_message_pair(
        UUID(conversation_id), "Second question", "Second answer"
    )
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "Third question", "conversation_id": conversation_id},
    )

    assert response.status_code == 200
    assert [
        (message.role, message.content) for message in captured[0].messages
    ] == [
        ("user", "First question"),
        ("assistant", "First answer"),
        ("user", "Second question"),
        ("assistant", "Second answer"),
        ("user", "Third question"),
    ]


def test_chat_history_is_isolated_to_requested_conversation(monkeypatch):
    first_id = client.post("/conversations", json={}).json()["id"]
    second_id = client.post("/conversations", json={}).json()["id"]
    database.save_message_pair(
        UUID(first_id), "First conversation question", "Answer one"
    )
    database.save_message_pair(
        UUID(second_id), "Private other question", "Private answer"
    )
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "Continue", "conversation_id": first_id},
    )

    assert response.status_code == 200
    contents = [message.content for message in captured[0].messages]
    assert "First conversation question" in contents
    assert "Private other question" not in contents
    assert "Private answer" not in contents


def test_chat_does_not_duplicate_a_current_message_already_in_history(
    monkeypatch,
):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    original_get = database.get_conversation

    def include_current(conversation_key):
        conversation = original_get(conversation_key)
        conversation["messages"].append(
            {"role": "user", "content": "Retry this message"}
        )
        return conversation

    monkeypatch.setattr(database, "get_conversation", include_current)
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={
            "message": "Retry this message",
            "conversation_id": conversation_id,
        },
    )

    assert response.status_code == 200
    assert [
        message.content for message in captured[0].messages
    ] == ["Retry this message"]


def test_chat_history_respects_recent_message_and_character_limits(monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    database.save_message_pair(
        UUID(conversation_id), "Older question", "Older answer"
    )
    database.save_message_pair(
        UUID(conversation_id), "Recent question", "Recent answer"
    )
    monkeypatch.setattr(api_routes, "MAX_RECENT_CONVERSATION_MESSAGES", 2)
    monkeypatch.setattr(api_routes, "MAX_CONVERSATION_CONTEXT_CHARACTERS", 100)
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "Current", "conversation_id": conversation_id},
    )

    assert response.status_code == 200
    assert [
        (message.role, message.content) for message in captured[0].messages
    ] == [
        ("user", "Recent question"),
        ("assistant", "Recent answer"),
        ("user", "Current"),
    ]


def test_chat_history_character_budget_keeps_most_recent_content(monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    database.save_message_pair(
        UUID(conversation_id), "Earlier", "Older reply"
    )
    database.save_message_pair(
        UUID(conversation_id), "Recent", "Latest reply"
    )
    monkeypatch.setattr(api_routes, "MAX_CONVERSATION_CONTEXT_CHARACTERS", 5)
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "Current", "conversation_id": conversation_id},
    )

    assert response.status_code == 200
    assert [
        (message.role, message.content) for message in captured[0].messages
    ] == [("assistant", "Lates"), ("user", "Current")]


def test_chat_context_budget_includes_history_and_retrieved_context(monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]
    database.save_message_pair(
        UUID(conversation_id), "Previous", "Answer"
    )

    def bounded_context(message: str, *, max_characters: int) -> str:
        return "x" * max_characters

    monkeypatch.setattr(
        "app.api.routes.context_builder.build_context_prompt", bounded_context
    )
    captured = _capture_generation(monkeypatch)

    response = client.post(
        "/chat",
        json={"message": "Current", "conversation_id": conversation_id},
    )

    assert response.status_code == 200
    history_characters = sum(
        len(message.content) for message in captured[0].messages[:-1]
    )
    assert history_characters + len(captured[0].context) <= config.MAX_CONTEXT_CHARACTERS


@pytest.mark.parametrize("value", ["not-a-number", "0", "-1"])
def test_conversation_settings_reject_invalid_values(monkeypatch, value):
    monkeypatch.setenv("TEST_CONVERSATION_SETTING", value)
    with pytest.raises(ValueError, match="positive integer"):
        config._positive_int_setting("TEST_CONVERSATION_SETTING", 1)


def test_chat_rejects_empty_and_whitespace_messages() -> None:
    for message in ("", "   "):
        response = client.post("/chat", json={"message": message})
        assert response.status_code == 422


def test_chat_rejects_messages_over_limit() -> None:
    response = client.post("/chat", json={"message": "x" * 4001})

    assert response.status_code == 422


def test_chat_maps_ollama_unavailable_to_503(monkeypatch) -> None:
    def raise_unavailable(message: str) -> str:
        raise ollama_client.OllamaUnavailableError

    monkeypatch.setattr(ollama_client, "generate_answer", raise_unavailable)

    response = client.post("/chat", json={"message": "Hi"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "AI provider is unavailable. Try again shortly."
    }


def test_chat_provider_errors_are_generic_and_logged_without_sensitive_details(
    monkeypatch, caplog
) -> None:
    sensitive_detail = "api_key=private-secret prompt=private-user-text"

    def fail(request):
        raise ProviderUnavailableError(sensitive_detail)

    monkeypatch.setattr(omniroute.router, "generate", fail)

    response = client.post("/chat", json={"message": "private-user-text"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "AI provider is unavailable. Try again shortly."
    }
    assert sensitive_detail not in response.text
    assert sensitive_detail not in caplog.text
    assert "provider unavailable" in caplog.text


def test_chat_maps_capacity_limit_to_retryable_503(monkeypatch) -> None:
    def fail(request):
        raise ProviderCapacityError("do not expose this detail")

    monkeypatch.setattr(omniroute.router, "generate", fail)

    response = client.post("/chat", json={"message": "Hi"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "AI service is at capacity. Try again shortly."
    }
    assert "do not expose" not in response.text


def test_chat_maps_timeout_to_504(monkeypatch) -> None:
    def raise_timeout(message: str) -> str:
        raise ollama_client.OllamaTimeoutError

    monkeypatch.setattr(ollama_client, "generate_answer", raise_timeout)

    response = client.post("/chat", json={"message": "Hi"})

    assert response.status_code == 504
    assert response.json() == {
        "detail": "AI provider timed out. Try again shortly."
    }


def test_chat_maps_invalid_model_response_to_502(monkeypatch) -> None:
    def raise_invalid_response(message: str) -> str:
        raise ollama_client.OllamaResponseError

    monkeypatch.setattr(ollama_client, "generate_answer", raise_invalid_response)

    response = client.post("/chat", json={"message": "Hi"})

    assert response.status_code == 502
    assert response.json() == {
        "detail": "AI provider returned an invalid response. Try again shortly."
    }


def test_ollama_client_rejects_invalid_response(monkeypatch) -> None:
    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"message": {"content": "  "}}),
    )

    try:
        ollama_client.generate_answer("Hi")
    except ollama_client.OllamaResponseError:
        return
    raise AssertionError("Expected invalid model response to be rejected")


def test_ollama_client_maps_timeout(monkeypatch) -> None:
    def raise_timeout(*args, **kwargs):
        raise requests.Timeout

    monkeypatch.setattr(requests, "post", raise_timeout)

    try:
        ollama_client.generate_answer("Hi")
    except ollama_client.OllamaTimeoutError:
        return
    raise AssertionError("Expected request timeout to be mapped")


def test_chat_includes_relevant_memory_and_excludes_irrelevant_one(monkeypatch) -> None:
    client.post(
        "/memories",
        json={
            "approved": True,
            "category": "writing",
            "content": "Use concise, practical answers with short examples.",
        },
    )
    client.post(
        "/memories",
        json={
            "approved": True,
            "category": "travel",
            "content": "Book the cheapest flight to Paris.",
        },
    )
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)

    response = client.post("/chat", json={"message": "Give me a concise explanation with a short example."})

    assert response.status_code == 200
    prompt = captured["prompt"]
    assert "Relevant saved memories" in prompt
    assert "concise" in prompt.lower()
    assert "cheap" not in prompt.lower()
    assert "Paris" not in prompt


def test_chat_keeps_plain_prompt_without_context_when_no_relevant_data(monkeypatch) -> None:
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)

    response = client.post("/chat", json={"message": "Plain chat without memories."})

    assert response.status_code == 200
    assert captured["prompt"] == "Plain chat without memories."


def test_common_words_do_not_retrieve_generic_memory(monkeypatch) -> None:
    client.post(
        "/memories",
        json={
            "approved": True,
            "category": "general",
            "content": "This is about the thing that you can use in the app.",
        },
    )
    captured = {}

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Answer"

    monkeypatch.setattr(
        ollama_client,
        "generate_answer",
        fake_generate,
    )

    response = client.post(
        "/chat",
        json={"message": "What is this and how can you use it?"},
    )

    assert response.status_code == 200
    assert captured["prompt"] == "What is this and how can you use it?"


def test_memory_retrieval_failure_logs_and_continues_without_context(
    monkeypatch, caplog
) -> None:
    def fail_retrieval():
        raise sqlite3.OperationalError("temporary memory database failure")

    captured = {}
    monkeypatch.setattr(database, "list_memories", fail_retrieval)

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Answer"

    monkeypatch.setattr(
        ollama_client,
        "generate_answer",
        fake_generate,
    )

    response = client.post("/chat", json={"message": "Explain database indexing."})

    assert response.status_code == 200
    assert captured["prompt"] == "Explain database indexing."
    assert any(
        "Context retrieval failed" in record.message for record in caplog.records
    )


def test_document_retrieval_failure_logs_and_continues_without_context(
    monkeypatch, caplog
) -> None:
    def fail_retrieval(query: str, limit: int):
        raise sqlite3.OperationalError("temporary document database failure")

    captured = {}
    monkeypatch.setattr(documents, "search_documents", fail_retrieval)

    def fake_generate(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Answer"

    monkeypatch.setattr(
        ollama_client,
        "generate_answer",
        fake_generate,
    )

    response = client.post("/chat", json={"message": "Explain Python indexing."})

    assert response.status_code == 200
    assert captured["prompt"] == "Explain Python indexing."
    assert any(
        "Context retrieval failed" in record.message for record in caplog.records
    )


def test_retrieval_failure_does_not_hide_ollama_errors(monkeypatch) -> None:
    monkeypatch.setattr(
        database,
        "list_memories",
        lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database down")),
    )
    monkeypatch.setattr(
        ollama_client,
        "generate_answer",
        lambda prompt: (_ for _ in ()).throw(ollama_client.OllamaUnavailableError()),
    )

    response = client.post("/chat", json={"message": "Explain databases."})

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "AI provider is unavailable. Try again shortly."
    )


def test_unrelated_context_builder_errors_are_not_hidden(monkeypatch) -> None:
    monkeypatch.setattr(
        database,
        "list_memories",
        lambda: (_ for _ in ()).throw(RuntimeError("unexpected retrieval bug")),
    )

    try:
        client.post("/chat", json={"message": "Explain databases."})
    except RuntimeError as exc:
        assert str(exc) == "unexpected retrieval bug"
    else:
        raise AssertionError("Unexpected retrieval errors must not be hidden")


def test_tests_use_a_database_separate_from_the_user_database(tmp_path) -> None:
    assert database.DB_PATH == tmp_path / "aurix-tests.sqlite3"
    assert database.DB_PATH != config.DATABASE_PATH
    assert database.DB_PATH.exists()
    assert database.DB_PATH.parent == tmp_path
