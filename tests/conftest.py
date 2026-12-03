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


@pytest.fixture(autouse=True)
def _sin_clave_real(monkeypatch):
    """Los tests nunca llaman a Groq de verdad."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
