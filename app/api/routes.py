"""HTTP endpoints for AURIX AI."""

import logging
import sqlite3
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.schemas import (
    AppInfo,
    CalculatorRequest,
    CalculatorResponse,
    ChatRequest,
    ChatResponse,
    ConversationCreateRequest,
    ConversationDetail,
    ConversationSummary,
    DocumentMetadataResponse,
    DocumentSearchRequest,
    DocumentSearchResult,
    HealthStatus,
    MemoryResponse,
    MemoryWriteRequest,
    NoteResponse,
    NoteWriteRequest,
    TaskResponse,
    TaskWriteRequest,
)
from app.config import (
    APP_NAME,
    APP_VERSION,
    MAX_DOCUMENT_SEARCH_RESULTS,
    MAX_DOCUMENT_FILENAME_LENGTH,
    MAX_DOCUMENT_UPLOAD_BYTES,
    MAX_CONTEXT_CHARACTERS,
    MAX_CONVERSATION_CONTEXT_CHARACTERS,
    MAX_RECENT_CONVERSATION_MESSAGES,
    OLLAMA_MODEL,
    TASK_STATUSES,
)
from app.services import context_builder, database, documents, omniroute
from app.services.calculator import CalculatorError, calculate
from app.services.omniroute.provider import (
    ProviderCapacityError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.omniroute.types import GenerationRequest, Message

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/", response_model=AppInfo)
def get_app_info() -> AppInfo:
    return AppInfo(name=APP_NAME, version=APP_VERSION, status="running")


@router.get("/health", response_model=HealthStatus)
def get_health() -> HealthStatus:
    health = omniroute.router.check_health()
    return HealthStatus(
        backend_available=True,
        ollama_available=health.available,
        model=OLLAMA_MODEL,
        model_available=health.model_available,
    )


@router.post("/tools/calculator", response_model=CalculatorResponse)
def calculate_expression(request: CalculatorRequest) -> CalculatorResponse:
    try:
        result = calculate(request.expression)
    except CalculatorError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CalculatorResponse(expression=request.expression, result=result)


def _build_conversation_messages(
    history: list[dict], current_message: str
) -> tuple[Message, ...]:
    if (
        history
        and history[-1].get("role") == "user"
        and history[-1].get("content") == current_message
    ):
        history = history[:-1]

    recent = history[-MAX_RECENT_CONVERSATION_MESSAGES:]
    remaining_characters = min(
        MAX_CONVERSATION_CONTEXT_CHARACTERS, MAX_CONTEXT_CHARACTERS
    )
    selected: list[Message] = []
    for entry in reversed(recent):
        if remaining_characters <= 0:
            break
        content = entry["content"]
        if len(content) > remaining_characters:
            content = content[:remaining_characters]
            selected.append(Message(role=entry["role"], content=content))
            break
        selected.append(Message(role=entry["role"], content=content))
        remaining_characters -= len(content)

    selected.reverse()
    selected.append(Message(role="user", content=current_message))
    return tuple(selected)


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    conversation = None
    if request.conversation_id is not None:
        try:
            conversation = database.get_conversation(request.conversation_id)
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=500, detail="Conversation storage is unavailable."
            ) from exc
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

    try:
        messages = _build_conversation_messages(
            conversation["messages"] if conversation is not None else [],
            request.message,
        )
        history_characters = sum(len(message.content) for message in messages[:-1])
        context = context_builder.build_context_prompt(
            request.message,
            max_characters=max(0, MAX_CONTEXT_CHARACTERS - history_characters),
        )
        result = omniroute.router.generate(
            GenerationRequest(
                messages=messages,
                model=OLLAMA_MODEL,
                context=context or None,
            )
        )
    except ProviderCapacityError as exc:
        logger.warning("OmniRoute generation rejected: capacity limit reached.")
        raise HTTPException(
            status_code=503,
            detail="AI service is at capacity. Try again shortly.",
        ) from exc
    except ProviderUnavailableError as exc:
        logger.warning("OmniRoute generation failed: provider unavailable.")
        raise HTTPException(
            status_code=503,
            detail="AI provider is unavailable. Try again shortly.",
        ) from exc
    except ProviderTimeoutError as exc:
        logger.warning("OmniRoute generation failed: provider timed out.")
        raise HTTPException(
            status_code=504,
            detail="AI provider timed out. Try again shortly.",
        ) from exc
    except ProviderResponseError as exc:
        logger.warning("OmniRoute generation failed: invalid provider response.")
        raise HTTPException(
            status_code=502,
            detail="AI provider returned an invalid response. Try again shortly.",
        ) from exc

    if request.conversation_id is not None:
        try:
            database.save_message_pair(
                request.conversation_id, request.message, result.content
            )
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=500, detail="Conversation could not be saved."
            ) from exc
        except LookupError as exc:
            raise HTTPException(
                status_code=404, detail="Conversation not found."
            ) from exc

    return ChatResponse(answer=result.content, model=result.model_name)


@router.post("/conversations", response_model=ConversationSummary, status_code=201)
def create_conversation(request: ConversationCreateRequest) -> dict:
    try:
        return database.create_conversation(request.title)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Conversation storage is unavailable."
        ) from exc


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict]:
    try:
        return database.list_conversations(limit)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Conversation storage is unavailable."
        ) from exc


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: UUID) -> dict:
    try:
        conversation = database.get_conversation(conversation_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Conversation storage is unavailable."
        ) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


@router.delete("/conversations/{conversation_id}", status_code=204)
def remove_conversation(conversation_id: UUID) -> Response:
    try:
        deleted = database.delete_conversation(conversation_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Conversation storage is unavailable."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return Response(status_code=204)


@router.get("/memories", response_model=list[MemoryResponse])
def list_memories() -> list[dict]:
    try:
        return database.list_memories()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Memory storage is unavailable."
        ) from exc


@router.post("/memories", response_model=MemoryResponse, status_code=201)
def create_memory(request: MemoryWriteRequest) -> dict:
    try:
        return database.create_memory(request.category, request.content)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Memory could not be saved."
        ) from exc


@router.patch("/memories/{memory_id}", response_model=MemoryResponse)
def edit_memory(memory_id: UUID, request: MemoryWriteRequest) -> dict:
    try:
        memory = database.update_memory(memory_id, request.category, request.content)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Memory could not be updated."
        ) from exc
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory not found.")
    return memory


@router.delete("/memories/{memory_id}", status_code=204)
def remove_memory(memory_id: UUID) -> Response:
    try:
        deleted = database.delete_memory(memory_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Memory could not be deleted."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found.")
    return Response(status_code=204)


@router.get("/notes", response_model=list[NoteResponse])
def list_notes() -> list[dict]:
    try:
        return database.list_notes()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Note storage is unavailable."
        ) from exc


@router.post("/notes", response_model=NoteResponse, status_code=201)
def create_note(request: NoteWriteRequest) -> dict:
    try:
        return database.create_note(request.title, request.content)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Note could not be saved.") from exc


@router.get("/notes/{note_id}", response_model=NoteResponse)
def get_note(note_id: UUID) -> dict:
    try:
        note = database.get_note(note_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Note storage is unavailable."
        ) from exc
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.put("/notes/{note_id}", response_model=NoteResponse)
def edit_note(note_id: UUID, request: NoteWriteRequest) -> dict:
    try:
        note = database.update_note(note_id, request.title, request.content)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Note could not be updated."
        ) from exc
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.delete("/notes/{note_id}", status_code=204)
def remove_note(note_id: UUID) -> Response:
    try:
        deleted = database.delete_note(note_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Note could not be deleted."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Note not found.")
    return Response(status_code=204)


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(status: str | None = Query(default=None)) -> list[dict]:
    if status is not None and status not in TASK_STATUSES:
        raise HTTPException(
            status_code=422,
            detail="Status must be pending, in_progress, or completed.",
        )
    try:
        return database.list_tasks(status)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Task storage is unavailable."
        ) from exc


@router.post("/tasks", response_model=TaskResponse, status_code=201)
def create_task(request: TaskWriteRequest) -> dict:
    try:
        return database.create_task(request.title, request.description, request.status)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="Task could not be saved.") from exc


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: UUID) -> dict:
    try:
        task = database.get_task(task_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Task storage is unavailable."
        ) from exc
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task


@router.put("/tasks/{task_id}", response_model=TaskResponse)
def edit_task(task_id: UUID, request: TaskWriteRequest) -> dict:
    try:
        task = database.update_task(
            task_id, request.title, request.description, request.status
        )
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Task could not be updated."
        ) from exc
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task


@router.delete("/tasks/{task_id}", status_code=204)
def remove_task(task_id: UUID) -> Response:
    try:
        deleted = database.delete_task(task_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Task could not be deleted."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found.")
    return Response(status_code=204)


@router.post("/documents", response_model=DocumentMetadataResponse, status_code=201)
async def upload_document(
    request: Request,
    filename: str = Query(min_length=1, max_length=MAX_DOCUMENT_FILENAME_LENGTH),
) -> dict:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail="Content-Length header is invalid."
            ) from exc
        if declared_size < 0:
            raise HTTPException(
                status_code=400, detail="Content-Length header is invalid."
            )
        if declared_size > MAX_DOCUMENT_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413, detail="Document exceeds the 1 MiB upload limit."
            )

    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_DOCUMENT_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413, detail="Document exceeds the 1 MiB upload limit."
            )
        raw.extend(chunk)

    media_type = (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    try:
        return documents.upload_document(filename, media_type, bytes(raw))
    except documents.DocumentTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except documents.DocumentTypeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except documents.DocumentValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Document metadata could not be saved."
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail="Document could not be stored locally."
        ) from exc


@router.get("/documents", response_model=list[DocumentMetadataResponse])
def list_documents() -> list[dict]:
    try:
        return documents.list_documents()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Document storage is unavailable."
        ) from exc


@router.get("/documents/{document_id}", response_model=DocumentMetadataResponse)
def get_document(document_id: UUID) -> dict:
    try:
        document = database.get_document(document_id)
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Document storage is unavailable."
        ) from exc
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {key: value for key, value in document.items() if key != "storage_name"}


@router.post("/documents/search", response_model=list[DocumentSearchResult])
def search_documents(
    request: DocumentSearchRequest,
    limit: int = Query(default=10, ge=1, le=MAX_DOCUMENT_SEARCH_RESULTS),
) -> list[dict]:
    try:
        return documents.search_documents(request.query, limit)
    except documents.DocumentValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except documents.DocumentStorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Document storage is unavailable."
        ) from exc


@router.delete("/documents/{document_id}", status_code=204)
def remove_document(document_id: UUID) -> Response:
    try:
        deleted = documents.delete_document(document_id)
    except documents.DocumentStorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail="Document could not be removed."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found.")
    return Response(status_code=204)
