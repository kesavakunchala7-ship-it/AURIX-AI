import pytest

from app import config
from app.services import database


@pytest.fixture(autouse=True)
def isolate_local_data(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "aurix-tests.sqlite3")
    monkeypatch.setattr(config, "DOCUMENTS_DIR", tmp_path / "documents")
    database.initialize_database()
