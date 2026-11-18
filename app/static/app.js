const form = document.querySelector("#chat-form");
const input = document.querySelector("#message-input");
const sendButton = document.querySelector("#send-button");
const messageStream = document.querySelector("#message-stream");
const welcome = document.querySelector("#welcome");
const chatList = document.querySelector("#chat-list");
const newChatButton = document.querySelector("#new-chat");
const toggleSidebarButton = document.querySelector("#toggle-sidebar");
const sidebar = document.querySelector(".sidebar");
const sidebarBackdrop = document.querySelector("#sidebar-backdrop");
const memoryDialog = document.querySelector("#memory-dialog");
const memoryList = document.querySelector("#memory-list");
const memoryStatus = document.querySelector("#memory-status");
const memoryEditor = document.querySelector("#memory-editor");
const memoryForm = document.querySelector("#memory-form");
const memoryCategory = document.querySelector("#memory-category");
const memoryContent = document.querySelector("#memory-content");
const memoryApproval = document.querySelector("#memory-approval");
const editorError = document.querySelector("#editor-error");
const workspaceDialog = document.querySelector("#workspace-dialog");
const workspaceEditor = document.querySelector("#workspace-editor");
const workspaceForm = document.querySelector("#workspace-form");
const workspaceTitle = document.querySelector("#workspace-item-title");
const workspaceNoteContent = document.querySelector("#workspace-note-content");
const workspaceTaskDescription = document.querySelector("#workspace-task-description");
const workspaceTaskStatus = document.querySelector("#workspace-task-status");
const workspaceEditorError = document.querySelector("#workspace-editor-error");
const notesList = document.querySelector("#notes-list");
const tasksList = document.querySelector("#tasks-list");
const notesStatus = document.querySelector("#notes-status");
const tasksStatus = document.querySelector("#tasks-status");
const documentsStatus = document.querySelector("#documents-status");
const documentsList = document.querySelector("#documents-list");
const documentFileInput = document.querySelector("#document-file");
const documentSearchInput = document.querySelector("#document-search");
const charCount = document.querySelector("#char-count");
const connectionState = document.querySelector("#connection-state");
const connectionLabel = document.querySelector("#connection-label");

let chats = [];
let activeChatId = null;
let activeMessages = [];
let isSending = false;
let editingMemoryId = null;
let memories = [];
let notes = [];
let tasks = [];
let activeWorkspaceType = "note";
let editingWorkspaceId = null;
let documents = [];
let documentSearchMode = false;

async function apiFailure(response, fallback) {
  const payload = await response.json().catch(() => ({}));
  const detail = typeof payload.detail === "string" ? payload.detail : `${fallback} (HTTP ${response.status}).`;
  return new Error(detail);
}

function createChat() {
  activeChatId = null;
  activeMessages = [];
  renderChatList();
  renderMessages();
  input.focus();
}

function renderChatList() {
  chatList.replaceChildren();
  if (chats.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-list";
    empty.textContent = "Your conversations will appear here.";
    chatList.append(empty);
    return;
  }

  for (const chat of chats) {
    const row = document.createElement("div");
    row.className = `chat-row${chat.id === activeChatId ? " active" : ""}`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chat-item";
    button.setAttribute("aria-current", chat.id === activeChatId ? "page" : "false");
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l1.8-3.1A7.5 7.5 0 1 1 20 11.5Z");
    icon.append(path);
    const title = document.createElement("span");
    title.textContent = chat.title;
    button.append(icon, title);
    button.addEventListener("click", () => openConversation(chat.id));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "delete-chat";
    remove.setAttribute("aria-label", `Delete conversation: ${chat.title}`);
    remove.title = "Delete conversation";
    remove.textContent = "×";
    remove.addEventListener("click", () => deleteConversation(chat.id));
    row.append(button, remove);
    chatList.append(row);
  }
}

function appendMessage(role, text, { loading = false, error = false, model = "" } = {}) {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}${error ? " message-error" : ""}`;
  if (loading) wrapper.dataset.loading = "true";

  const avatar = document.createElement("span");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = role === "assistant" ? "A" : "YOU";

  const content = document.createElement("div");
  content.className = "message-content";
  const label = document.createElement("p");
  label.className = "message-label";
  label.textContent = role === "assistant" ? `AURIX AI${model ? ` · ${model}` : ""}` : "YOU";
  content.append(label);

  if (loading) {
    const dots = document.createElement("div");
    dots.className = "typing";
    dots.setAttribute("role", "status");
    dots.setAttribute("aria-label", "AURIX is thinking");
    for (let index = 0; index < 3; index += 1) dots.append(document.createElement("span"));
    content.append(dots);
  } else {
    const paragraph = document.createElement("p");
    paragraph.className = "message-text";
    paragraph.textContent = text;
    content.append(paragraph);
    if (role === "assistant" && !error) {
      const save = document.createElement("button");
      save.type = "button";
      save.className = "save-memory-link";
      save.textContent = "Save as memory";
      save.addEventListener("click", () => openMemoryEditor(text));
      content.append(save);
    }
  }

  wrapper.append(avatar, content);
  messageStream.append(wrapper);
  messageStream.scrollTop = messageStream.scrollHeight;
  return wrapper;
}

function renderMessages() {
  messageStream.replaceChildren();
  if (activeMessages.length === 0) {
    if (welcome) messageStream.append(welcome);
    return;
  }
  for (const message of activeMessages) {
    appendMessage(message.role, message.content, { model: message.model, error: message.error });
  }
}

function setSuggestionsDisabled(disabled) {
  welcome?.querySelectorAll(".suggestion").forEach((button) => {
    button.disabled = disabled;
  });
}

async function checkHealth() {
  try {
    const response = await fetch("/health");
    if (!response.ok) throw new Error("Health check failed");
    const health = await response.json();
    const available = health.ollama_available && health.model_available;
    connectionState.classList.toggle("available", available);
    connectionState.classList.toggle("unavailable", !available);
    connectionLabel.textContent = available ? "Local model ready" : "Local model unavailable";
  } catch {
    connectionState.classList.remove("available");
    connectionState.classList.add("unavailable");
    connectionLabel.textContent = "API unavailable";
  }
}

async function loadConversations() {
  const empty = document.createElement("p");
  empty.className = "empty-list";
  empty.textContent = "Loading saved conversations…";
  chatList.replaceChildren(empty);
  try {
    const response = await fetch("/conversations");
    if (!response.ok) throw await apiFailure(response, "Could not load saved conversations");
    chats = await response.json();
    renderChatList();
    if (chats.length > 0) await openConversation(chats[0].id);
  } catch (error) {
    chatList.replaceChildren();
    const message = document.createElement("p");
    message.className = "empty-list error-state";
    message.textContent = error.message;
    chatList.append(message);
  }
}

async function openConversation(conversationId, allowDuringSend = false) {
  if (isSending && !allowDuringSend) return;
  activeChatId = conversationId;
  activeMessages = [];
  renderChatList();
  messageStream.replaceChildren();
  const loading = document.createElement("p");
  loading.className = "conversation-loading";
  loading.textContent = "Loading conversation…";
  messageStream.append(loading);
  try {
    const response = await fetch(`/conversations/${encodeURIComponent(conversationId)}`);
    if (!response.ok) throw await apiFailure(response, "Could not open this conversation");
    const conversation = await response.json();
    activeMessages = conversation.messages;
    renderMessages();
  } catch (error) {
    messageStream.replaceChildren();
    appendMessage("assistant", error.message, { error: true });
  }
}

async function deleteConversation(conversationId) {
  if (isSending || !window.confirm("Delete this conversation and all its messages? This cannot be undone.")) return;
  try {
    const response = await fetch(`/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" });
    if (!response.ok) throw await apiFailure(response, "Could not delete this conversation");
    chats = chats.filter((chat) => chat.id !== conversationId);
    if (activeChatId === conversationId) {
      activeChatId = null;
      activeMessages = [];
      renderMessages();
    }
    renderChatList();
  } catch (error) {
    window.alert(error.message);
  }
}

function setMemoryStatus(message, kind = "") {
  memoryStatus.textContent = message;
  memoryStatus.className = `memory-status${kind ? ` ${kind}` : ""}`;
}

function renderMemories() {
  memoryList.replaceChildren();
  if (memories.length === 0) {
    const empty = document.createElement("p");
    empty.className = "memory-empty";
    empty.textContent = "No saved memories yet. Add one only when you choose to.";
    memoryList.append(empty);
    return;
  }
  for (const memory of memories) {
    const item = document.createElement("article");
    item.className = "memory-item";
    const category = document.createElement("span");
    category.className = "memory-category";
    category.textContent = memory.category;
    const content = document.createElement("p");
    content.className = "memory-content-preview";
    content.textContent = memory.content;
    const actions = document.createElement("div");
    actions.className = "memory-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "secondary-action";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => openMemoryEditor(memory.content, memory));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "danger-action";
    remove.textContent = "Delete";
    remove.addEventListener("click", () => deleteMemory(memory.id));
    actions.append(edit, remove);
    item.append(category, content, actions);
    memoryList.append(item);
  }
}

async function loadMemories() {
  setMemoryStatus("Loading saved memories…", "loading");
  memoryList.replaceChildren();
  try {
    const response = await fetch("/memories");
    if (!response.ok) throw new Error("Could not load saved memories.");
    memories = await response.json();
    renderMemories();
    setMemoryStatus(`${memories.length} saved ${memories.length === 1 ? "memory" : "memories"}.`, "success");
  } catch (error) {
    setMemoryStatus(error.message, "error");
  }
}

function openMemoryEditor(content = "", memory = null) {
  editingMemoryId = memory?.id || null;
  document.querySelector("#editor-title").textContent = editingMemoryId ? "Edit memory" : "Save a memory";
  document.querySelector("#save-memory").textContent = editingMemoryId ? "Save changes" : "Save memory";
  memoryCategory.value = memory?.category || "general";
  memoryContent.value = content;
  memoryApproval.checked = false;
  editorError.textContent = "";
  memoryEditor.showModal();
}

async function deleteMemory(memoryId) {
  if (!window.confirm("Delete this saved memory? This cannot be undone.")) return;
  setMemoryStatus("Deleting memory…", "loading");
  try {
    const response = await fetch(`/memories/${encodeURIComponent(memoryId)}`, { method: "DELETE" });
    if (!response.ok) throw new Error("Could not delete this memory.");
    memories = memories.filter((memory) => memory.id !== memoryId);
    renderMemories();
    setMemoryStatus("Memory deleted.", "success");
  } catch (error) {
    setMemoryStatus(error.message, "error");
  }
}

async function saveMemory(event) {
  event.preventDefault();
  if (!memoryForm.reportValidity()) return;
  const isEditing = Boolean(editingMemoryId);
  const action = isEditing ? "update this memory" : "save this memory";
  if (!window.confirm(`Confirm: ${action} on this device?`)) return;
  editorError.textContent = "";
  const saveButton = document.querySelector("#save-memory");
  saveButton.disabled = true;
  saveButton.textContent = isEditing ? "Saving changes…" : "Saving…";
  try {
    const response = await fetch(
      isEditing ? `/memories/${encodeURIComponent(editingMemoryId)}` : "/memories",
      {
        method: isEditing ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          approved: true,
          category: memoryCategory.value,
          content: memoryContent.value,
        }),
      },
    );
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || "Could not save this memory.");
    setMemoryStatus(isEditing ? "Memory updated." : "Memory saved.", "success");
    memoryEditor.close();
    await loadMemories();
    setMemoryStatus(isEditing ? "Memory updated." : "Memory saved.", "success");
  } catch (error) {
    editorError.textContent = error.message;
  } finally {
    saveButton.disabled = false;
    saveButton.textContent = isEditing ? "Save changes" : "Save memory";
  }
}

function setWorkspaceStatus(type, message, state = "") {
  const status = type === "note" ? notesStatus : tasksStatus;
  status.textContent = message;
  status.className = `workspace-status${state ? ` ${state}` : ""}`;
}

function renderNotes() {
  notesList.replaceChildren();
  if (notes.length === 0) {
    const empty = document.createElement("p");
    empty.className = "workspace-empty";
    empty.textContent = "No notes yet. Add one when you want to keep something.";
    notesList.append(empty);
    return;
  }
  for (const note of notes) {
    const item = document.createElement("article");
    item.className = "workspace-item";
    const title = document.createElement("h3");
    title.className = "workspace-item-title";
    title.textContent = note.title;
    const content = document.createElement("p");
    content.className = "workspace-item-content";
    content.textContent = note.content;
    const actions = document.createElement("div");
    actions.className = "workspace-item-actions";
    actions.append(
      createWorkspaceButton("Edit", "secondary-action", () => openWorkspaceEditor("note", note)),
      createWorkspaceButton("Delete", "danger-action", () => deleteWorkspaceItem("note", note)),
    );
    item.append(title, content, actions);
    notesList.append(item);
  }
}

function renderTasks() {
  tasksList.replaceChildren();
  if (tasks.length === 0) {
    const empty = document.createElement("p");
    empty.className = "workspace-empty";
    empty.textContent = "No tasks yet. Add a task to track a next step.";
    tasksList.append(empty);
    return;
  }
  for (const task of tasks) {
    const item = document.createElement("article");
    item.className = "workspace-item";
    const heading = document.createElement("div");
    heading.className = "workspace-item-heading";
    const title = document.createElement("h3");
    title.className = "workspace-item-title";
    title.textContent = task.title;
    const status = document.createElement("span");
    status.className = `task-status ${task.status}`;
    status.textContent = task.status.replace("_", " ");
    heading.append(title, status);
    const description = document.createElement("p");
    description.className = "workspace-item-content";
    description.textContent = task.description || "No description";
    const actions = document.createElement("div");
    actions.className = "workspace-item-actions";
    for (const nextStatus of ["pending", "in_progress", "completed"]) {
      if (nextStatus === task.status) continue;
      actions.append(createWorkspaceButton(`Set ${nextStatus.replace("_", " ")}`, "secondary-action", () => updateTaskStatus(task, nextStatus)));
    }
    actions.append(
      createWorkspaceButton("Edit", "secondary-action", () => openWorkspaceEditor("task", task)),
      createWorkspaceButton("Delete", "danger-action", () => deleteWorkspaceItem("task", task)),
    );
    item.append(heading, description, actions);
    tasksList.append(item);
  }
}

function createWorkspaceButton(label, className, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

async function loadNotes(successMessage = "") {
  setWorkspaceStatus("note", "Loading notes…");
  notesList.replaceChildren();
  try {
    const response = await fetch("/notes");
    if (!response.ok) throw await apiFailure(response, "Could not load notes");
    notes = await response.json();
    renderNotes();
    setWorkspaceStatus("note", successMessage || `${notes.length} ${notes.length === 1 ? "note" : "notes"}.`, "success");
  } catch (error) {
    setWorkspaceStatus("note", error.message, "error");
  }
}

async function loadTasks(successMessage = "") {
  setWorkspaceStatus("task", "Loading tasks…");
  tasksList.replaceChildren();
  try {
    const response = await fetch("/tasks");
    if (!response.ok) throw await apiFailure(response, "Could not load tasks");
    tasks = await response.json();
    renderTasks();
    setWorkspaceStatus("task", successMessage || `${tasks.length} ${tasks.length === 1 ? "task" : "tasks"}.`, "success");
  } catch (error) {
    setWorkspaceStatus("task", error.message, "error");
  }
}

function openWorkspaceEditor(type, item = null) {
  activeWorkspaceType = type;
  editingWorkspaceId = item?.id || null;
  const isTask = type === "task";
  document.querySelector("#workspace-editor-title").textContent = editingWorkspaceId
    ? (isTask ? "Edit task" : "Edit note")
    : (isTask ? "Add task" : "Add note");
  document.querySelector("#save-workspace-item").textContent = editingWorkspaceId ? "Save changes" : "Save";
  document.querySelector("#note-content-field").hidden = isTask;
  document.querySelector("#task-fields").hidden = !isTask;
  workspaceNoteContent.required = !isTask;
  workspaceTaskDescription.required = false;
  workspaceTitle.value = item?.title || "";
  workspaceNoteContent.value = item?.content || "";
  workspaceTaskDescription.value = item?.description || "";
  workspaceTaskStatus.value = item?.status || "pending";
  workspaceEditorError.textContent = "";
  workspaceEditor.showModal();
}

async function saveWorkspaceItem(event) {
  event.preventDefault();
  if (!workspaceForm.reportValidity()) return;
  const isTask = activeWorkspaceType === "task";
  const type = activeWorkspaceType;
  const endpoint = isTask ? "/tasks" : "/notes";
  const payload = isTask
    ? { title: workspaceTitle.value, description: workspaceTaskDescription.value || null, status: workspaceTaskStatus.value }
    : { title: workspaceTitle.value, content: workspaceNoteContent.value };
  const url = editingWorkspaceId ? `${endpoint}/${encodeURIComponent(editingWorkspaceId)}` : endpoint;
  const button = document.querySelector("#save-workspace-item");
  button.disabled = true;
  button.textContent = "Saving…";
  workspaceEditorError.textContent = "";
  setWorkspaceStatus(type, editingWorkspaceId ? "Saving changes…" : "Saving…");
  try {
    const response = await fetch(url, {
      method: editingWorkspaceId ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw await apiFailure(response, `Could not save ${type}`);
    workspaceEditor.close();
    setWorkspaceStatus(type, isTask ? "Task saved." : "Note saved.", "success");
    if (isTask) await loadTasks(editingWorkspaceId ? "Task updated." : "Task saved.");
    else await loadNotes(editingWorkspaceId ? "Note updated." : "Note saved.");
  } catch (error) {
    workspaceEditorError.textContent = error.message;
    setWorkspaceStatus(type, error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = editingWorkspaceId ? "Save changes" : "Save";
  }
}

async function updateTaskStatus(task, status) {
  setWorkspaceStatus("task", "Updating task status…");
  try {
    const response = await fetch(`/tasks/${encodeURIComponent(task.id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: task.title, description: task.description, status }),
    });
    if (!response.ok) throw await apiFailure(response, "Could not update task status");
    await loadTasks();
    setWorkspaceStatus("task", "Task status updated.", "success");
  } catch (error) {
    setWorkspaceStatus("task", error.message, "error");
  }
}

async function deleteWorkspaceItem(type, item) {
  const label = type === "task" ? "task" : "note";
  if (!window.confirm(`Delete this ${label}? This cannot be undone.`)) return;
  setWorkspaceStatus(type, `Deleting ${label}…`);
  try {
    const response = await fetch(`/${type === "task" ? "tasks" : "notes"}/${encodeURIComponent(item.id)}`, { method: "DELETE" });
    if (!response.ok) throw await apiFailure(response, `Could not delete ${label}`);
    const deletedMessage = `${label === "task" ? "Task" : "Note"} deleted.`;
    if (type === "task") await loadTasks(deletedMessage);
    else await loadNotes(deletedMessage);
  } catch (error) {
    setWorkspaceStatus(type, error.message, "error");
  }
}

function setDocumentsStatus(message, state = "") {
  documentsStatus.textContent = message;
  documentsStatus.className = `workspace-status${state ? ` ${state}` : ""}`;
}

function createDocumentRow(documentRecord, snippet = null) {
  const item = document.createElement("article");
  item.className = "workspace-item";
  const heading = document.createElement("div");
  heading.className = "workspace-item-heading";
  const title = document.createElement("h3");
  title.className = "workspace-item-title";
  title.textContent = documentRecord.filename;
  const metadata = document.createElement("span");
  metadata.className = "upload-limit";
  metadata.textContent = snippet === null
    ? `${formatBytes(documentRecord.size_bytes)} · ${documentRecord.text_length} characters`
    : "Search match";
  heading.append(title, metadata);
  item.append(heading);

  if (snippet !== null) {
    const excerpt = document.createElement("p");
    excerpt.className = "document-result-snippet";
    excerpt.textContent = snippet;
    item.append(excerpt);
  }

  const actions = document.createElement("div");
  actions.className = "workspace-item-actions";
  actions.append(createWorkspaceButton("Delete", "danger-action", () => deleteUploadedDocument(documentRecord)));
  item.append(actions);
  return item;
}

function renderDocuments() {
  documentsList.replaceChildren();
  if (documents.length === 0) {
    const empty = document.createElement("p");
    empty.className = "workspace-empty";
    empty.textContent = documentSearchMode
      ? "No uploaded documents match this search."
      : "No uploaded documents yet. Choose a .txt or .md file to begin.";
    documentsList.append(empty);
    return;
  }
  for (const item of documents) {
    documentsList.append(createDocumentRow(item.document, item.snippet));
  }
}

function formatBytes(size) {
  return size < 1024 ? `${size} bytes` : `${(size / 1024).toFixed(1)} KiB`;
}

async function loadDocuments() {
  documentSearchMode = false;
  setDocumentsStatus("Loading uploaded documents…", "loading");
  documentsList.replaceChildren();
  try {
    const response = await fetch("/documents");
    if (!response.ok) throw await apiFailure(response, "Could not load documents");
    const records = await response.json();
    documents = records.map((record) => ({ document: record, snippet: null }));
    renderDocuments();
    setDocumentsStatus(`${records.length} uploaded ${records.length === 1 ? "document" : "documents"}.`, "success");
  } catch (error) {
    documents = [];
    renderDocuments();
    setDocumentsStatus(error.message, "error");
  }
}

async function uploadSelectedDocument(file) {
  if (!file) return;
  const extension = file.name.toLowerCase().split(".").pop();
  if (!["txt", "md"].includes(extension)) {
    setDocumentsStatus("Only .txt and .md files are accepted.", "error");
    documentFileInput.value = "";
    return;
  }
  if (file.size === 0) {
    setDocumentsStatus("Empty documents are not accepted.", "error");
    documentFileInput.value = "";
    return;
  }
  if (file.size > 1024 * 1024) {
    setDocumentsStatus("The selected file exceeds the 1 MiB upload limit.", "error");
    documentFileInput.value = "";
    return;
  }

  const mediaType = extension === "md" ? "text/markdown" : "text/plain";
  setDocumentsStatus(`Uploading ${file.name}…`, "loading");
  documentFileInput.disabled = true;
  try {
    const response = await fetch(`/documents?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": mediaType },
      body: file,
    });
    if (!response.ok) throw await apiFailure(response, "Upload failed");
    documentSearchInput.value = "";
    await loadDocuments();
    setDocumentsStatus(`${file.name} uploaded successfully.`, "success");
  } catch (error) {
    setDocumentsStatus(error.message, "error");
  } finally {
    documentFileInput.disabled = false;
    documentFileInput.value = "";
  }
}

async function searchUploadedDocuments() {
  const query = documentSearchInput.value.trim();
  if (!query) {
    await loadDocuments();
    return;
  }
  documentSearchMode = true;
  setDocumentsStatus("Searching uploaded documents…", "loading");
  documentsList.replaceChildren();
  try {
    const response = await fetch("/documents/search?limit=20", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
    if (!response.ok) throw await apiFailure(response, "Document search failed");
    const results = await response.json();
    documents = results.map((result) => ({
      document: { id: result.document_id, filename: result.filename, size_bytes: 0, text_length: 0 },
      snippet: result.snippet,
    }));
    renderDocuments();
    setDocumentsStatus(`${results.length} matching ${results.length === 1 ? "result" : "results"}.`, "success");
  } catch (error) {
    documents = [];
    renderDocuments();
    setDocumentsStatus(error.message, "error");
  }
}

async function deleteUploadedDocument(item) {
  if (!window.confirm(`Delete uploaded document “${item.document.filename}”? This cannot be undone.`)) return;
  setDocumentsStatus(`Deleting ${item.document.filename}…`, "loading");
  try {
    const response = await fetch(`/documents/${encodeURIComponent(item.document.id)}`, { method: "DELETE" });
    if (!response.ok) throw await apiFailure(response, "Could not delete document");
    if (documentSearchMode && documentSearchInput.value.trim()) {
      await searchUploadedDocuments();
    } else {
      await loadDocuments();
    }
    setDocumentsStatus(`${item.document.filename} deleted.`, "success");
  } catch (error) {
    setDocumentsStatus(error.message, "error");
  }
}

async function sendMessage(rawMessage) {
  const message = rawMessage.trim();
  if (!message || isSending) return;
  let createdConversationId = null;
  isSending = true;
  sendButton.disabled = true;
  input.disabled = true;
  setSuggestionsDisabled(true);
  if (welcome?.isConnected) welcome.remove();
  appendMessage("user", message);
  const loadingMessage = appendMessage("assistant", "", { loading: true });
  input.value = "";
  updateInputState();

  try {
    if (!activeChatId) {
      const createResponse = await fetch("/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: message.slice(0, 60) }),
      });
      if (!createResponse.ok) throw await apiFailure(createResponse, "Could not create a conversation");
      const conversation = await createResponse.json();
      activeChatId = conversation.id;
      createdConversationId = conversation.id;
      chats.unshift(conversation);
      renderChatList();
    }
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, conversation_id: activeChatId }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof payload.detail === "string" ? payload.detail : `Request failed (HTTP ${response.status}).`;
      throw new Error(detail);
    }
    if (typeof payload.answer !== "string" || !payload.answer.trim()) {
      throw new Error("AURIX returned an empty or invalid response.");
    }
    loadingMessage.remove();
    appendMessage("assistant", payload.answer, { model: payload.model || "" });
    activeMessages.push(
      { role: "user", content: message },
      { role: "assistant", content: payload.answer, model: payload.model || "" },
    );
    await loadConversations();
    await openConversation(activeChatId, true);
  } catch (error) {
    const detail = error instanceof TypeError ? "Could not reach the local AURIX API. Check that the backend is running." : error.message;
    loadingMessage.remove();
    appendMessage("assistant", detail, { error: true });
    if (createdConversationId) {
      await fetch(`/conversations/${encodeURIComponent(createdConversationId)}`, { method: "DELETE" }).catch(() => {});
      chats = chats.filter((chat) => chat.id !== createdConversationId);
      activeChatId = null;
      renderChatList();
    }
  } finally {
    isSending = false;
    sendButton.disabled = false;
    input.disabled = false;
    setSuggestionsDisabled(false);
    input.focus();
    checkHealth();
  }
}

function updateInputState() {
  charCount.textContent = `${input.value.length} / 4000`;
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  sendButton.disabled = isSending || !input.value.trim();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(input.value);
});

input.addEventListener("input", updateInputState);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

newChatButton.addEventListener("click", () => {
  if (isSending) return;
  closeSidebar();
  createChat();
});

function closeSidebar() {
  sidebar.classList.remove("open");
  sidebarBackdrop.classList.remove("open");
  toggleSidebarButton.setAttribute("aria-expanded", "false");
  toggleSidebarButton.setAttribute("aria-label", "Open chat navigation");
  toggleSidebarButton.title = "Open chat navigation";
}

toggleSidebarButton.addEventListener("click", () => {
  const isOpen = sidebar.classList.toggle("open");
  sidebarBackdrop.classList.toggle("open", isOpen);
  toggleSidebarButton.setAttribute("aria-expanded", String(isOpen));
  toggleSidebarButton.setAttribute("aria-label", isOpen ? "Close chat navigation" : "Open chat navigation");
  toggleSidebarButton.title = isOpen ? "Close chat navigation" : "Open chat navigation";
});

sidebarBackdrop.addEventListener("click", closeSidebar);

document.querySelectorAll("#open-memories, #open-memories-mobile").forEach((button) => {
  button.addEventListener("click", () => {
    memoryDialog.showModal();
    loadMemories();
  });
});

document.querySelector("#close-memories").addEventListener("click", () => memoryDialog.close());
document.querySelector("#new-memory").addEventListener("click", () => openMemoryEditor());
document.querySelector("#close-editor").addEventListener("click", () => memoryEditor.close());
document.querySelector("#cancel-editor").addEventListener("click", () => memoryEditor.close());
memoryForm.addEventListener("submit", saveMemory);

document.querySelectorAll("#open-workspace, #open-workspace-mobile").forEach((button) => {
  button.addEventListener("click", () => {
    workspaceDialog.showModal();
    loadNotes();
    loadTasks();
    loadDocuments();
  });
});
document.querySelector("#close-workspace").addEventListener("click", () => workspaceDialog.close());
document.querySelector("#notes-tab").addEventListener("click", () => setWorkspaceTab("notes"));
document.querySelector("#tasks-tab").addEventListener("click", () => setWorkspaceTab("tasks"));
document.querySelector("#documents-tab").addEventListener("click", () => setWorkspaceTab("documents"));
document.querySelector("#add-note").addEventListener("click", () => openWorkspaceEditor("note"));
document.querySelector("#add-task").addEventListener("click", () => openWorkspaceEditor("task"));
documentFileInput.addEventListener("change", () => uploadSelectedDocument(documentFileInput.files?.[0]));
document.querySelector("#search-documents").addEventListener("click", searchUploadedDocuments);
document.querySelector("#clear-document-search").addEventListener("click", () => {
  documentSearchInput.value = "";
  loadDocuments();
});
documentSearchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    searchUploadedDocuments();
  }
});
document.querySelector("#close-workspace-editor").addEventListener("click", () => workspaceEditor.close());
document.querySelector("#cancel-workspace-editor").addEventListener("click", () => workspaceEditor.close());
workspaceForm.addEventListener("submit", saveWorkspaceItem);

function setWorkspaceTab(tab) {
  const notesSelected = tab === "notes";
  const tasksSelected = tab === "tasks";
  const documentsSelected = tab === "documents";
  document.querySelector("#notes-tab").classList.toggle("active", notesSelected);
  document.querySelector("#notes-tab").setAttribute("aria-selected", String(notesSelected));
  document.querySelector("#tasks-tab").classList.toggle("active", tasksSelected);
  document.querySelector("#tasks-tab").setAttribute("aria-selected", String(tasksSelected));
  document.querySelector("#documents-tab").classList.toggle("active", documentsSelected);
  document.querySelector("#documents-tab").setAttribute("aria-selected", String(documentsSelected));
  document.querySelector("#notes-panel").hidden = !notesSelected;
  document.querySelector("#tasks-panel").hidden = !tasksSelected;
  document.querySelector("#documents-panel").hidden = !documentsSelected;
}

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    if (isSending) return;
    input.value = button.dataset.prompt || "";
    updateInputState();
    form.requestSubmit();
  });
});

createChat();
loadConversations();
loadMemories();
checkHealth();
updateInputState();