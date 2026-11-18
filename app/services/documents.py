"""Safe storage and search for user-selected plain-text documents."""

from pathlib import Path
from uuid import UUID, uuid4

from app import config
from app.services import database


class DocumentValidationError(ValueError):
    """The upload or search request violates document limits or policy."""


class DocumentTypeError(DocumentValidationError):
    """The filename extension or declared media type is not supported."""


class DocumentNotFoundError(LookupError):
    """The requested document does not exist."""


class DocumentStorageError(RuntimeError):
    """A stored document is unavailable or cannot be safely accessed."""


class DocumentTooLargeError(DocumentValidationError):
    """The uploaded request exceeds the configured byte limit."""


ALLOWED_MIME_TYPES = {
    ".txt": {"text/plain"},
    ".md": {"text/markdown", "text/plain"},
}


def _validate_filename(filename: str) -> tuple[str, str]:
    if not filename or len(filename) > config.MAX_DOCUMENT_FILENAME_LENGTH:
        raise DocumentValidationError(
            "Filename is empty or exceeds the allowed length."
        )
    if any(char in filename for char in ("/", "\\", "\x00")) or ".." in filename:
        raise DocumentValidationError("Filename must be a simple name, not a path.")
    if any(ord(char) < 32 or ord(char) == 127 for char in filename):
        raise DocumentValidationError(
            "Filename contains unsupported control characters."
        )
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_MIME_TYPES:
        raise DocumentTypeError("Only .txt and .md documents are accepted.")
    display_name = Path(filename).name.strip()
    if display_name in {"", ".", ".."}:
        raise DocumentValidationError("Filename is invalid.")
    return display_name, extension


def _safe_path(storage_name: str) -> Path:
    name = Path(storage_name)
    if name.name != storage_name or name.suffix not in ALLOWED_MIME_TYPES:
        raise DocumentStorageError("Stored document metadata is invalid.")
    try:
        UUID(name.stem)
    except ValueError as exc:
        raise DocumentStorageError("Stored document metadata is invalid.") from exc
    root = Path(config.DOCUMENTS_DIR).resolve()
    candidate = root / name.name
    if candidate.is_symlink():
        raise DocumentStorageError("Stored document metadata is invalid.")
    target = candidate.resolve()
    if target.parent != root:
        raise DocumentStorageError("Stored document metadata is invalid.")
    return target


def upload_document(filename: str, media_type: str, raw: bytes) -> dict:
    display_name, extension = _validate_filename(filename)
    if media_type not in ALLOWED_MIME_TYPES[extension]:
        raise DocumentTypeError(
            "Content type does not match the allowed document type."
        )
    if not raw:
        raise DocumentValidationError("Empty documents are not accepted.")
    if len(raw) > config.MAX_DOCUMENT_UPLOAD_BYTES:
        raise DocumentTooLargeError("Document exceeds the 1 MiB upload limit.")

    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise DocumentValidationError(
            "Document must contain valid UTF-8 text."
        ) from exc
    if not text.strip():
        raise DocumentValidationError("Empty documents are not accepted.")
    if any(ord(character) < 32 and character not in "\n\r\t\f" for character in text):
        raise DocumentValidationError("Binary content is not accepted.")

    document_id = uuid4()
    storage_name = f"{document_id}{extension}"
    target = _safe_path(storage_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    created_file = False
    try:
        with target.open("xb") as file:
            created_file = True
            file.write(raw)
        return database.create_document(
            document_id=document_id,
            display_filename=display_name,
            storage_name=storage_name,
            media_type=media_type,
            size_bytes=len(raw),
            text_length=len(text),
            max_documents=config.MAX_STORED_DOCUMENTS,
        )
    except OverflowError as exc:
        if created_file:
            target.unlink(missing_ok=True)
        raise DocumentValidationError("The document library is full.") from exc
    except Exception:
        if created_file:
            target.unlink(missing_ok=True)
        raise


def list_documents() -> list[dict]:
    return database.list_documents()


def get_document(document_id: UUID) -> dict:
    record = database.get_document(document_id)
    if record is None:
        raise DocumentNotFoundError("Document not found.")
    path = _safe_path(record["storage_name"])
    try:
        if (
            path.stat().st_size != record["size_bytes"]
            or record["size_bytes"] > config.MAX_DOCUMENT_UPLOAD_BYTES
        ):
            raise DocumentStorageError("Stored document failed integrity checks.")
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig", errors="strict")
    except DocumentStorageError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise DocumentStorageError("Stored document is unavailable.") from exc
    if len(raw) != record["size_bytes"] or len(text) != record["text_length"]:
        raise DocumentStorageError("Stored document failed integrity checks.")
    return {key: value for key, value in record.items() if key != "storage_name"} | {
        "text": text
    }


def _source_offset(source: str, folded_offset: int) -> int:
    consumed = 0
    for index, character in enumerate(source):
        next_length = consumed + len(character.casefold())
        if next_length > folded_offset:
            return index
        consumed = next_length
    return len(source)


def search_documents(query: str, limit: int) -> list[dict]:
    normalized_query = query.strip()
    if not normalized_query:
        raise DocumentValidationError("Search query must not be blank.")
    if len(normalized_query) > config.MAX_DOCUMENT_SEARCH_LENGTH:
        raise DocumentValidationError("Search query exceeds 200 characters.")

    results = []
    for record in database.list_documents():
        try:
            document = get_document(UUID(record["id"]))
        except DocumentStorageError:
            raise
        text = document["text"]
        folded_text = text.casefold()
        folded_query = normalized_query.casefold()
        folded_offset = folded_text.find(folded_query)
        if folded_offset < 0:
            continue
        match_start = _source_offset(text, folded_offset)
        start = max(0, match_start - config.MAX_DOCUMENT_SNIPPET_LENGTH // 3)
        has_prefix = start > 0
        content_budget = config.MAX_DOCUMENT_SNIPPET_LENGTH - int(has_prefix)
        end = min(len(text), start + content_budget)
        has_suffix = end < len(text)
        if has_suffix:
            end -= 1
        snippet = text[start:end]
        if has_prefix:
            snippet = "…" + snippet
        if has_suffix:
            snippet += "…"
        results.append(
            {
                "document_id": document["id"],
                "filename": document["filename"],
                "snippet": snippet,
            }
        )
        if len(results) >= limit:
            break
    return results


def delete_document(document_id: UUID) -> bool:
    record = database.get_document(document_id)
    if record is None:
        return False
    path = _safe_path(record["storage_name"])
    original_bytes = None
    try:
        if path.exists():
            if path.is_dir() or path.stat().st_size > config.MAX_DOCUMENT_UPLOAD_BYTES:
                raise DocumentStorageError("Stored document failed integrity checks.")
            original_bytes = path.read_bytes()
        path.unlink(missing_ok=True)
        deleted = database.delete_document(document_id)
    except OSError as exc:
        if original_bytes is not None and not path.exists():
            try:
                with path.open("xb") as stored_file:
                    stored_file.write(original_bytes)
            except OSError as restore_error:
                raise DocumentStorageError(
                    "Document removal failed and local restoration was unsuccessful."
                ) from restore_error
        raise DocumentStorageError(
            "Document could not be removed from local storage."
        ) from exc
    except Exception:
        if original_bytes is not None and not path.exists():
            try:
                with path.open("xb") as stored_file:
                    stored_file.write(original_bytes)
            except OSError as restore_error:
                raise DocumentStorageError(
                    "Document removal failed and local restoration was unsuccessful."
                ) from restore_error
        raise
    if not deleted:
        if original_bytes is not None and not path.exists():
            with path.open("xb") as stored_file:
                stored_file.write(original_bytes)
        raise DocumentStorageError("Document record changed during deletion.")
    return True
