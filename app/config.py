"""Central configuration for the local AURIX AI API."""

import os
from pathlib import Path

APP_NAME = "AURIX AI"
APP_VERSION = "0.1.0"


def _positive_int_setting(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer.") from exc
    if parsed < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = os.getenv("AURIX_OLLAMA_MODEL", "qwen2.5:1.5b-instruct")
OLLAMA_TIMEOUT_SECONDS = 90
OLLAMA_CONTEXT_TOKENS = 2048
OLLAMA_OUTPUT_TOKENS = 256
OMNIROUTE_DEFAULT_PROVIDER = "ollama"
OMNIROUTE_MAX_CONCURRENT_GENERATIONS = int(
    os.getenv("AURIX_OMNIROUTE_MAX_CONCURRENT_GENERATIONS", "2")
)

MAX_MESSAGE_LENGTH = 4000
MAX_MEMORY_LENGTH = 4000
MAX_CONVERSATION_TITLE_LENGTH = 120
MAX_NOTE_TITLE_LENGTH = 120
MAX_NOTE_CONTENT_LENGTH = 10000
MAX_TASK_TITLE_LENGTH = 160
MAX_TASK_DESCRIPTION_LENGTH = 4000
TASK_STATUSES = ("pending", "in_progress", "completed")
MAX_DOCUMENT_UPLOAD_BYTES = 1 * 1024 * 1024
MAX_STORED_DOCUMENTS = 100
MAX_DOCUMENT_FILENAME_LENGTH = 255
MAX_DOCUMENT_SEARCH_LENGTH = 200
MAX_DOCUMENT_SEARCH_RESULTS = 20
MAX_DOCUMENT_SNIPPET_LENGTH = 240

MAX_CONTEXT_MEMORIES = 3
MAX_CONTEXT_DOCUMENTS = 2
MAX_CONTEXT_SNIPPET_CHARS = 260
MAX_CONTEXT_CHARACTERS = 3000
MAX_RECENT_CONVERSATION_MESSAGES = _positive_int_setting(
    "AURIX_MAX_RECENT_CONVERSATION_MESSAGES", 12
)
MAX_CONVERSATION_CONTEXT_CHARACTERS = _positive_int_setting(
    "AURIX_MAX_CONVERSATION_CONTEXT_CHARACTERS", 1500
)

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = Path(
    os.getenv("AURIX_DATABASE_PATH", str(PROJECT_DIR / "data" / "aurix.sqlite3"))
).expanduser()
DOCUMENTS_DIR = Path(
    os.getenv("AURIX_DOCUMENTS_DIR", str(PROJECT_DIR / "data" / "documents"))
).expanduser()
