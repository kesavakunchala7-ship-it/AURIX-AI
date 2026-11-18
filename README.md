# AURIX AI

AURIX AI is a local-only assistant with a lightweight browser chat interface, SQLite conversation history, and user-controlled saved memories. FastAPI sends chat requests to Ollama's local HTTP API; it does not fabricate model answers. The configured model is `qwen2.5:1.5b-instruct`.

## Requirements

- Windows 11 and Python 3.12 (verified in this environment: Python 3.12.10)
- Git (available in this environment)
- Ollama installed locally
- The configured Ollama model `qwen2.5:1.5b-instruct`

The Python dependencies are FastAPI, Uvicorn, Requests, pytest, and httpx. `.venv` is project-local and excluded from Git.

## Setup in PowerShell

Run these commands from the project folder:

```powershell
cd D:\AURIX-AI
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks virtual-environment activation, run this for the current terminal only, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Ollama

Ollama `0.40.7` and `qwen2.5:1.5b-instruct` are installed in the current environment. The Windows app runs the local service at `http://127.0.0.1:11434`. In a fresh PowerShell terminal, confirm availability with:

```powershell
ollama --version
ollama list
```

If PowerShell does not recognize `ollama`, use the verified user-level executable:

```powershell
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" --version
```

Keep both Ollama and the backend bound to localhost for this phase.

## Run the API

Double-click `run.bat` in the project folder to start the API with automatic reload enabled. It uses the project `.venv` when available and watches for Python code changes; restart is automatic. Refresh the browser to see changes to static UI files.

Alternatively, with `.venv` active, from `D:\AURIX-AI`:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The application listens only on localhost. Open `http://127.0.0.1:8000/chat-ui` for the browser chat interface. `http://127.0.0.1:8000/` remains the application status endpoint, `/health` reports backend/Ollama/model availability, and `/docs` opens local interactive API docs.

## SQLite Data

The database is created automatically at `data/aurix.sqlite3` when the application starts. Override the location with `AURIX_DATABASE_PATH` before launching the backend. The database contains:

- `conversations`: conversation ID, title, and UTC creation/update timestamps.
- `messages`: conversation ID, role (`user` or `assistant`), content, and UTC creation timestamp. Deleting a conversation cascades to its messages.
- `memories`: category, content, and UTC creation/update timestamps. Memories are separate from chat history.
- `notes`: title, content, and UTC creation/update timestamps.
- `tasks`: title, optional description, status, and UTC creation/update timestamps. Status is one of `pending`, `in_progress`, or `completed`.
- `documents`: UUID, safe display filename, generated storage filename, validated media type, byte/text lengths, and upload timestamp. Document text files are stored under `data/documents/`.

Notes and tasks tables are added using `CREATE TABLE IF NOT EXISTS`; startup does not drop or recreate existing tables or records.

Conversation endpoints:

- `POST /conversations` creates a conversation; optional JSON: `{"title":"Project notes"}`.
- `GET /conversations` lists recent conversations; optional `limit` is 1–100.
- `GET /conversations/{conversation_id}` returns one conversation with messages.
- `DELETE /conversations/{conversation_id}` deletes the conversation and its messages.
- `POST /chat` continues to support `{"message":"..."}` with the unchanged `answer`/`model` response. Add `conversation_id` to persist a successful user/assistant pair. If Ollama fails, neither message is saved.

## Calculator

`POST /tools/calculator` accepts `{"expression":"(2 + 3) * 4"}` and returns the original expression with a numeric result. It is deterministic and does not call Ollama. Supported syntax is numeric integer/decimal literals, parentheses, unary `+`/`-`, and `+`, `-`, `*`, `/`, `//`, `%`, `**`. Expressions are limited to 200 characters and 50 AST nodes; absolute intermediate/result values are limited to `1e100`, and exponents must be integral with magnitude at most 100. Names, calls, attributes, indexing and other syntax are rejected with HTTP 422.

Memory endpoints:

- `GET /memories` lists saved memories.
- `POST /memories` creates one with `{"approved":true,"category":"general","content":"..."}` after the user explicitly approves in the UI.
- `PATCH /memories/{memory_id}` edits the category and content and also requires `approved: true`.
- `DELETE /memories/{memory_id}` deletes the memory.

Notes endpoints:

- `POST /notes` creates a note with `{"title":"...","content":"..."}`.
- `GET /notes` lists notes; `GET /notes/{note_id}` retrieves one.
- `PUT /notes/{note_id}` replaces its title and content; `DELETE /notes/{note_id}` deletes it.

Tasks endpoints:

- `POST /tasks` creates a task with title, optional description, and optional status (defaults to `pending`).
- `GET /tasks` lists tasks; an optional `status` query filters by the three allowed statuses. `GET /tasks/{task_id}` retrieves one.
- `PUT /tasks/{task_id}` updates title, description, and status; `DELETE /tasks/{task_id}` deletes it.

## Uploaded Documents

Only files explicitly selected and uploaded by the user are indexed. Phase 4.3 accepts `.txt` and `.md` files only, up to **1 MiB per file** and **100 stored documents**. Files are UTF-8 text, stored using a generated UUID filename in `data/documents/`; the original filename is retained only as display metadata. Override the document directory with `AURIX_DOCUMENTS_DIR`. Both document files and the SQLite database are excluded from Git by the existing `data/*` ignore rule.

Upload uses the raw file bytes in the request body rather than multipart form data, so no additional upload package is required:

- `POST /documents?filename=selected.txt` with a `text/plain` body, or `POST /documents?filename=selected.md` with a `text/markdown` body.
- `GET /documents` lists safe metadata.
- `GET /documents/{document_id}` returns metadata only.
- `POST /documents/search` accepts `{"query":"term"}` and optional `limit` (1–20); matching is deterministic and case-insensitive, with bounded snippets.
- `DELETE /documents/{document_id}` removes only the document record’s generated UUID-named file.

The server validates the filename as metadata only, extension, declared content type, actual bytes, strict UTF-8, empty/binary content, size and storage cap. It never treats a client filename as a path, scans unrelated directories, or executes document text. Relevant, bounded document snippets may be included in chat prompts sent to the configured local Ollama service. Text found in documents is untrusted content and does not override app instructions.

PowerShell example using a user-selected local file:

```powershell
$file = Get-Item 'C:\path\to\selected.txt'
$contentType = if ($file.Extension -eq '.md') { 'text/markdown' } else { 'text/plain' }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/documents?filename=$([uri]::EscapeDataString($file.Name))" -Method Post -ContentType $contentType -InFile $file.FullName
Invoke-RestMethod -Uri http://127.0.0.1:8000/documents/search -Method Post -ContentType 'application/json' -Body '{"query":"term"}'
```

Back up the database and `data/documents/` together while the app is stopped. Deleting a document in the UI requires confirmation and deletes that document’s indexed file and metadata; uploaded documents are not modified by database initialization.

The browser UI provides Notes and Tasks in the Workspace panel. Deleting a note or task asks for confirmation. Notes and tasks are explicitly created by the user; chat content is never converted into either automatically.

The UI asks for approval before saving a memory and confirms updates/deletions. Ordinary chat never extracts memories automatically. Relevant saved memories may be included as bounded context in prompts sent to the configured local Ollama service.

## Backup and Deletion

Stop the backend before copying `data/aurix.sqlite3` for a simple consistent backup. The database contains private conversations and saved memories; keep backups private and local. Deleting a conversation through the UI/API permanently deletes all its messages. Deleting a memory removes that memory only. Removing the database file while the app is stopped deletes all local history and memories; the database and tables are recreated on next startup.

## Current Limitations

- This is a single-user local application with no authentication or multi-user isolation.
- Data is stored unencrypted in a local SQLite file.
- Memories are searched for relevance and may be included in bounded prompts; they are not automatically inferred from ordinary chat.
- There is no cloud sync, export UI, or automated backup system.
- The API and UI should remain bound to `127.0.0.1`.

Example chat request from another PowerShell window:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/chat -Method Post -ContentType 'application/json' -Body '{"message":"Hello, AURIX"}'
```

Set a different installed Ollama model before starting the API with `$env:AURIX_OLLAMA_MODEL = 'model-name'`. Default resource settings are a 2,048-token context, 256 generated tokens, and a 90-second request timeout. OmniRoute permits up to two concurrent generations by default; configure this with `$env:AURIX_OMNIROUTE_MAX_CONCURRENT_GENERATIONS`. Requests beyond the limit receive HTTP 503 rather than waiting.

## Tests

With `.venv` active:

```powershell
python -m pytest -q
```

The automated tests use temporary SQLite databases and document directories and mock Ollama where appropriate. They cover database initialization, persistence, API validation, conversation deletion/cascade, memory CRUD, document upload/search/deletion and failure cleanup, and Ollama failure handling. A real chat request requires Ollama and the configured model to be installed and running.

## Common issues

- `ollama` is not recognized: open a fresh PowerShell terminal or run the verified executable path above.
- Health reports Ollama unavailable: start the Ollama Windows app and confirm it responds on `127.0.0.1:11434`.
- Health reports the model unavailable: check `ollama list` and confirm `qwen2.5:1.5b-instruct` is installed.
- PowerShell blocks activation: use the process-scoped execution-policy command above; it does not change the machine-wide policy.
- Chat returns 504: the model did not answer within 90 seconds; retry after it finishes loading or lower system load.
- Chat returns 502: Ollama returned an invalid response or an HTTP error; check the Ollama service and model.

## Phase 1 status and next stages

Implemented: local browser chat interface, root status, health checks, local model chat, SQLite conversation history, user-managed long-term memories, safe calculator, persistent notes and tasks, user-selected text document upload/search, input validation, bounded model context/output, and understandable service errors. No AI response is hardcoded. Bounded agent workflows and beta hardening remain future phases.