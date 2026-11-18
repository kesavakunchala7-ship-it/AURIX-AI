"""FastAPI application entry point."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.config import APP_NAME
from app.services.database import initialize_database


async def lifespan(application: FastAPI):
    initialize_database()
    yield


app = FastAPI(title=APP_NAME, version="0.1.0", lifespan=lifespan)
app.include_router(router)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/chat-ui", include_in_schema=False)
def get_chat_ui() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )
