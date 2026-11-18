"""Persistence tests use isolated temporary SQLite databases."""

import sqlite3
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import database, ollama_client


@pytest.fixture
def temp_database(tmp_path, monkeypatch):
    db_path = tmp_path / "aurix-test.sqlite3"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    return db_path


@pytest.fixture
def client(temp_database):
    with TestClient(app) as test_client:
        yield test_client


def test_database_initialization_enables_foreign_keys(client, temp_database):
    connection = database._connect()
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = ?", ("table",)
            )
        }
    finally:
        connection.close()

    assert {"conversations", "messages", "memories"} <= tables


def test_conversation_and_message_persist_across_reinitialization(
    temp_database, monkeypatch
):
    monkeypatch.setattr(
        ollama_client, "generate_answer", lambda message: "Saved answer"
    )
    with TestClient(app) as first_run:
        response = first_run.post("/conversations", json={"title": "Persistent"})
        assert response.status_code == 201
        conversation_id = response.json()["id"]
        chat_response = first_run.post(
            "/chat",
            json={
                "message": "Remember this exchange",
                "conversation_id": conversation_id,
            },
        )
        assert chat_response.status_code == 200
        assert set(chat_response.json()) == {"answer", "model"}

    with TestClient(app) as restarted:
        restored = restarted.get(f"/conversations/{conversation_id}")

    assert restored.status_code == 200
    assert [message["role"] for message in restored.json()["messages"]] == [
        "user",
        "assistant",
    ]
    assert restored.json()["messages"][0]["content"] == "Remember this exchange"
    assert restored.json()["messages"][1]["content"] == "Saved answer"


def test_delete_conversation_cascades_to_messages(client):
    created = client.post("/conversations", json={}).json()
    conversation_id = UUID(created["id"])
    database.save_message_pair(conversation_id, "Question", "Answer")

    response = client.delete(f"/conversations/{conversation_id}")

    assert response.status_code == 204
    connection = database._connect()
    try:
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    finally:
        connection.close()


def test_conversation_list_and_not_found(client):
    assert client.get("/conversations").status_code == 200
    assert client.get("/conversations").json() == []

    created = client.post("/conversations", json={"title": "A chat"})
    assert created.status_code == 201
    assert client.get("/conversations").json()[0]["title"] == "A chat"
    assert client.get("/conversations/not-a-uuid").status_code == 422


def test_conversation_database_errors_return_safe_api_errors(client, monkeypatch):
    def fail_list(limit: int = 50):
        raise sqlite3.OperationalError("private database detail")

    def fail_create(title: str):
        raise sqlite3.OperationalError("private database detail")

    monkeypatch.setattr(database, "list_conversations", fail_list)
    monkeypatch.setattr(database, "create_conversation", fail_create)

    listed = client.get("/conversations")
    created = client.post("/conversations", json={"title": "A chat"})

    assert listed.status_code == 500
    assert listed.json() == {"detail": "Conversation storage is unavailable."}
    assert created.status_code == 500
    assert created.json() == {"detail": "Conversation storage is unavailable."}
    assert "private database detail" not in listed.text + created.text


def test_ollama_failure_does_not_save_partial_pair(client, monkeypatch):
    conversation_id = client.post("/conversations", json={}).json()["id"]

    def fail(message: str) -> str:
        raise ollama_client.OllamaUnavailableError

    monkeypatch.setattr(ollama_client, "generate_answer", fail)
    response = client.post(
        "/chat", json={"message": "Do not save", "conversation_id": conversation_id}
    )

    assert response.status_code == 503
    detail = client.get(f"/conversations/{conversation_id}").json()
    assert detail["messages"] == []


def test_memory_create_list_edit_and_delete(client):
    created = client.post(
        "/memories",
        json={
            "approved": True,
            "category": "preference",
            "content": "Use concise explanations",
        },
    )
    assert created.status_code == 201
    memory_id = created.json()["id"]
    assert client.get("/memories").json()[0]["content"] == "Use concise explanations"

    updated = client.patch(
        f"/memories/{memory_id}",
        json={
            "approved": True,
            "category": "writing",
            "content": "Prefer short examples",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["content"] == "Prefer short examples"

    deleted = client.delete(f"/memories/{memory_id}")
    assert deleted.status_code == 204
    assert client.get("/memories").json() == []


def test_invalid_conversation_and_memory_inputs_are_rejected(client):
    assert client.post("/conversations", json={"title": "  "}).status_code == 422
    assert (
        client.post(
            "/memories", json={"category": "x", "content": "No approval"}
        ).status_code
        == 422
    )
    assert (
        client.post("/memories", json={"category": "x", "content": " "}).status_code
        == 422
    )
    assert (
        client.post(
            "/memories", json={"category": "x", "content": "secret" * 1000}
        ).status_code
        == 422
    )


def test_memories_are_not_added_to_chat_prompt(client, monkeypatch):
    client.post(
        "/memories",
        json={
            "approved": True,
            "category": "private",
            "content": "User approved note",
        },
    )
    captured = {}

    def fake_generate(message: str) -> str:
        captured["message"] = message
        return "Answer"

    monkeypatch.setattr(ollama_client, "generate_answer", fake_generate)
    response = client.post("/chat", json={"message": "Hello"})

    assert response.status_code == 200
    assert captured["message"] == "Hello"


def test_notes_empty_crud_persistence_and_missing_ids(client, temp_database):
    assert client.get("/notes").status_code == 200
    assert client.get("/notes").json() == []

    created = client.post(
        "/notes", json={"title": "Shopping", "content": "Apples and tea"}
    )
    assert created.status_code == 201
    note_id = created.json()["id"]
    assert client.get(f"/notes/{note_id}").json()["content"] == "Apples and tea"
    assert client.get("/notes").json()[0]["id"] == note_id

    updated = client.put(
        f"/notes/{note_id}",
        json={"title": "Updated shopping", "content": "Apples, tea, rice"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated shopping"

    connection = database._connect()
    try:
        assert (
            connection.execute(
                "SELECT content FROM notes WHERE id = ?", (note_id,)
            ).fetchone()[0]
            == "Apples, tea, rice"
        )
    finally:
        connection.close()

    assert client.delete(f"/notes/{note_id}").status_code == 204
    assert client.get("/notes").json() == []
    assert client.get(f"/notes/{note_id}").status_code == 404
    assert client.get("/notes/not-a-uuid").status_code == 422


def test_task_empty_crud_status_filter_and_validation(client):
    assert client.get("/tasks").status_code == 200
    assert client.get("/tasks").json() == []

    created = client.post(
        "/tasks",
        json={"title": "Ship Phase 4", "description": "Review and test"},
    )
    assert created.status_code == 201
    task_id = created.json()["id"]
    assert created.json()["status"] == "pending"
    assert client.get(f"/tasks/{task_id}").status_code == 200
    assert client.get("/tasks?status=pending").json()[0]["id"] == task_id

    updated = client.put(
        f"/tasks/{task_id}",
        json={
            "title": "Ship Phase 4",
            "description": None,
            "status": "in_progress",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"
    assert client.get("/tasks?status=pending").json() == []
    assert client.get("/tasks?status=unknown").status_code == 422

    assert client.delete(f"/tasks/{task_id}").status_code == 204
    assert client.get("/tasks").json() == []
    assert client.get(f"/tasks/{task_id}").status_code == 404
    assert client.delete("/tasks/not-a-uuid").status_code == 422


def test_notes_tasks_validation_and_not_found(client):
    assert (
        client.post("/notes", json={"title": " ", "content": "Body"}).status_code == 422
    )
    assert client.post("/notes", json={"title": "Missing body"}).status_code == 422
    assert (
        client.post("/notes", json={"title": "x" * 121, "content": "Body"}).status_code
        == 422
    )
    assert client.post("/tasks", json={"title": " "}).status_code == 422
    assert (
        client.post(
            "/tasks", json={"title": "Invalid status", "status": "blocked"}
        ).status_code
        == 422
    )
    assert client.get("/tasks/not-a-uuid").status_code == 422


def test_additive_initialization_preserves_existing_phase3_records(
    temp_database, monkeypatch
):
    with TestClient(app) as test_client:
        conversation = test_client.post(
            "/conversations", json={"title": "Keep this conversation"}
        ).json()
        memory = test_client.post(
            "/memories",
            json={"approved": True, "category": "test", "content": "Keep this memory"},
        ).json()
        database.save_message_pair(
            UUID(conversation["id"]), "Keep this message", "Saved reply"
        )

    database.initialize_database()
    connection = database._connect()
    try:
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = ?", ("table",)
            )
        }
        stored_conversation = connection.execute(
            "SELECT title FROM conversations WHERE id = ?", (conversation["id"],)
        ).fetchone()[0]
        message_count = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ?",
            (conversation["id"],),
        ).fetchone()[0]
        stored_memory = connection.execute(
            "SELECT content FROM memories WHERE id = ?", (memory["id"],)
        ).fetchone()[0]
        assert {"notes", "tasks"} <= table_names
    finally:
        connection.close()

    assert stored_conversation == "Keep this conversation"
    assert message_count == 2
    assert stored_memory == "Keep this memory"
