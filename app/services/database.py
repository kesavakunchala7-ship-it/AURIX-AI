"""SQLite persistence for conversations and user-controlled memories."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.config import DATABASE_PATH

DB_PATH = DATABASE_PATH


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def _connection():
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    with _connection() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL CHECK (status IN ('pending', 'in_progress', 'completed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                display_filename TEXT NOT NULL,
                storage_name TEXT NOT NULL UNIQUE,
                media_type TEXT NOT NULL CHECK (media_type IN ('text/plain', 'text/markdown')),
                size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
                text_length INTEGER NOT NULL CHECK (text_length > 0),
                uploaded_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_conversations_updated
                ON conversations(updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
                ON messages(conversation_id, created_at, id);
            CREATE INDEX IF NOT EXISTS idx_memories_category_updated
                ON memories(category, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_notes_updated
                ON notes(updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_tasks_status_updated
                ON tasks(status, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_documents_uploaded
                ON documents(uploaded_at DESC);
            """)


def create_conversation(title: str) -> dict[str, Any]:
    conversation_id = str(uuid4())
    timestamp = utc_timestamp()
    with _connection() as connection:
        connection.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conversation_id, title, timestamp, timestamp),
        )
    return {
        "id": conversation_id,
        "title": title,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def list_conversations(limit: int = 50) -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            """SELECT c.id, c.title, c.created_at, c.updated_at,
                      (SELECT content FROM messages m
                       WHERE m.conversation_id = c.id
                       ORDER BY m.created_at, m.id LIMIT 1) AS preview
               FROM conversations c ORDER BY c.updated_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_conversation(conversation_id: UUID) -> dict[str, Any] | None:
    with _connection() as connection:
        row = connection.execute(
            "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
            (str(conversation_id),),
        ).fetchone()
        if row is None:
            return None
        messages = connection.execute(
            """SELECT id, role, content, created_at FROM messages
               WHERE conversation_id = ? ORDER BY created_at, rowid""",
            (str(conversation_id),),
        ).fetchall()
    result = dict(row)
    result["messages"] = [dict(message) for message in messages]
    return result


def delete_conversation(conversation_id: UUID) -> bool:
    with _connection() as connection:
        cursor = connection.execute(
            "DELETE FROM conversations WHERE id = ?", (str(conversation_id),)
        )
    return cursor.rowcount > 0


def save_message_pair(
    conversation_id: UUID, user_content: str, assistant_content: str
) -> None:
    timestamp = utc_timestamp()
    conversation_key = str(conversation_id)
    with _connection() as connection:
        exists = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ?", (conversation_key,)
        ).fetchone()
        if exists is None:
            raise LookupError("Conversation not found")
        connection.executemany(
            """INSERT INTO messages (id, conversation_id, role, content, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (str(uuid4()), conversation_key, "user", user_content, timestamp),
                (
                    str(uuid4()),
                    conversation_key,
                    "assistant",
                    assistant_content,
                    timestamp,
                ),
            ],
        )
        connection.execute(
            "UPDATE conversations SET updated_at = ?, title = CASE WHEN title = 'New conversation' THEN ? ELSE title END WHERE id = ?",
            (timestamp, user_content[:60], conversation_key),
        )


def create_memory(category: str, content: str) -> dict[str, Any]:
    memory_id = str(uuid4())
    timestamp = utc_timestamp()
    with _connection() as connection:
        connection.execute(
            "INSERT INTO memories (id, category, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (memory_id, category, content, timestamp, timestamp),
        )
    return {
        "id": memory_id,
        "category": category,
        "content": content,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def list_memories() -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            "SELECT id, category, content, created_at, updated_at FROM memories ORDER BY updated_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def update_memory(
    memory_id: UUID, category: str, content: str
) -> dict[str, Any] | None:
    timestamp = utc_timestamp()
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE memories SET category = ?, content = ?, updated_at = ? WHERE id = ?",
            (category, content, timestamp, str(memory_id)),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT id, category, content, created_at, updated_at FROM memories WHERE id = ?",
            (str(memory_id),),
        ).fetchone()
    return dict(row)


def delete_memory(memory_id: UUID) -> bool:
    with _connection() as connection:
        cursor = connection.execute(
            "DELETE FROM memories WHERE id = ?", (str(memory_id),)
        )
    return cursor.rowcount > 0


def create_note(title: str, content: str) -> dict[str, Any]:
    note_id = str(uuid4())
    timestamp = utc_timestamp()
    with _connection() as connection:
        connection.execute(
            "INSERT INTO notes (id, title, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (note_id, title, content, timestamp, timestamp),
        )
    return {
        "id": note_id,
        "title": title,
        "content": content,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def list_notes() -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            "SELECT id, title, content, created_at, updated_at FROM notes ORDER BY updated_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_note(note_id: UUID) -> dict[str, Any] | None:
    with _connection() as connection:
        row = connection.execute(
            "SELECT id, title, content, created_at, updated_at FROM notes WHERE id = ?",
            (str(note_id),),
        ).fetchone()
    return dict(row) if row is not None else None


def update_note(note_id: UUID, title: str, content: str) -> dict[str, Any] | None:
    timestamp = utc_timestamp()
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (title, content, timestamp, str(note_id)),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT id, title, content, created_at, updated_at FROM notes WHERE id = ?",
            (str(note_id),),
        ).fetchone()
    return dict(row)


def delete_note(note_id: UUID) -> bool:
    with _connection() as connection:
        cursor = connection.execute("DELETE FROM notes WHERE id = ?", (str(note_id),))
    return cursor.rowcount > 0


def create_task(title: str, description: str | None, status: str) -> dict[str, Any]:
    task_id = str(uuid4())
    timestamp = utc_timestamp()
    with _connection() as connection:
        connection.execute(
            "INSERT INTO tasks (id, title, description, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, title, description, status, timestamp, timestamp),
        )
    return {
        "id": task_id,
        "title": title,
        "description": description,
        "status": status,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def list_tasks(status: str | None = None) -> list[dict[str, Any]]:
    with _connection() as connection:
        if status is None:
            rows = connection.execute(
                "SELECT id, title, description, status, created_at, updated_at FROM tasks ORDER BY updated_at DESC"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT id, title, description, status, created_at, updated_at FROM tasks WHERE status = ? ORDER BY updated_at DESC",
                (status,),
            ).fetchall()
    return [dict(row) for row in rows]


def get_task(task_id: UUID) -> dict[str, Any] | None:
    with _connection() as connection:
        row = connection.execute(
            "SELECT id, title, description, status, created_at, updated_at FROM tasks WHERE id = ?",
            (str(task_id),),
        ).fetchone()
    return dict(row) if row is not None else None


def update_task(
    task_id: UUID, title: str, description: str | None, status: str
) -> dict[str, Any] | None:
    timestamp = utc_timestamp()
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE tasks SET title = ?, description = ?, status = ?, updated_at = ? WHERE id = ?",
            (title, description, status, timestamp, str(task_id)),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT id, title, description, status, created_at, updated_at FROM tasks WHERE id = ?",
            (str(task_id),),
        ).fetchone()
    return dict(row)


def delete_task(task_id: UUID) -> bool:
    with _connection() as connection:
        cursor = connection.execute("DELETE FROM tasks WHERE id = ?", (str(task_id),))
    return cursor.rowcount > 0


def count_documents() -> int:
    with _connection() as connection:
        return connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]


def create_document(
    document_id: UUID,
    display_filename: str,
    storage_name: str,
    media_type: str,
    size_bytes: int,
    text_length: int,
    max_documents: int,
) -> dict[str, Any]:
    timestamp = utc_timestamp()
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        count = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        if count >= max_documents:
            raise OverflowError("Document storage limit reached.")
        connection.execute(
            """INSERT INTO documents
               (id, display_filename, storage_name, media_type, size_bytes, text_length, uploaded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                str(document_id),
                display_filename,
                storage_name,
                media_type,
                size_bytes,
                text_length,
                timestamp,
            ),
        )
    return {
        "id": str(document_id),
        "filename": display_filename,
        "media_type": media_type,
        "size_bytes": size_bytes,
        "text_length": text_length,
        "uploaded_at": timestamp,
    }


def list_documents() -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            """SELECT id, display_filename AS filename, media_type, size_bytes,
                      text_length, uploaded_at
               FROM documents ORDER BY uploaded_at DESC, id"""
        ).fetchall()
    return [dict(row) for row in rows]


def get_document(document_id: UUID) -> dict[str, Any] | None:
    with _connection() as connection:
        row = connection.execute(
            """SELECT id, display_filename AS filename, storage_name, media_type,
                      size_bytes, text_length, uploaded_at
               FROM documents WHERE id = ?""",
            (str(document_id),),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_document(document_id: UUID) -> dict[str, Any] | None:
    with _connection() as connection:
        row = connection.execute(
            "SELECT id, storage_name FROM documents WHERE id = ?",
            (str(document_id),),
        ).fetchone()
        if row is None:
            return None
        connection.execute("DELETE FROM documents WHERE id = ?", (str(document_id),))
    return dict(row)
