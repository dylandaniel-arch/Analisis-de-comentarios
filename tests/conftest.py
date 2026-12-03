import os
import tempfile
from pathlib import Path

import pytest

# Base de datos temporal ANTES de importar la app
_tmpdir = tempfile.mkdtemp(prefix="ecommerce-ia-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmpdir) / 'test.db').as_posix()}"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = ("admin", "secreto-de-test")

_AI_VARS = [
    "AI_PROVIDER",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GEMINI_FALLBACK_MODEL",
]


@pytest.fixture(autouse=True)
def _entorno_controlado(monkeypatch):
    """Los tests nunca llaman a una IA real y usan credenciales de admin conocidas."""
    for var in _AI_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ADMIN_USER", ADMIN[0])
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN[1])


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
