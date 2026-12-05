import os
import tempfile
from pathlib import Path

import pytest

# Base de datos temporal ANTES de importar la app
_tmpdir = tempfile.mkdtemp(prefix="moderador-ia-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmpdir) / 'test.db').as_posix()}"

from fastapi.testclient import TestClient  # noqa: E402

from app import ai_service  # noqa: E402
from app.ai_service import ModerationOutcome  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import ModeracionIA  # noqa: E402

ADMIN = ("admin", "secreto-de-test")

_AI_VARS = [
    "AI_PROVIDER",
    "AI_API_KEY",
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
    # Cada test empieza sin modelos «en pausa» ni modelos marcados sin razonamiento configurable.
    monkeypatch.setattr(ai_service, "_modelo_pausado_hasta", {})
    monkeypatch.setattr(ai_service, "_modelos_sin_thinking", set())


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


def ia_falsa(decision="aprobado", categorias=(), motivo="", confianza=0.9):
    """Sustituto asíncrono de ai_service.procesar_con_ia que devuelve una decisión fija."""

    async def _procesar(texto, tema=None):
        resultado = ModeracionIA(decision=decision, categorias=list(categorias), motivo=motivo, confianza=confianza)
        return ModerationOutcome(resultado, None, "modelo-test")

    return _procesar


def ia_caida(error="La IA tardó demasiado en responder."):
    async def _procesar(texto, tema=None):
        return ModerationOutcome(None, error, "modelo-test")

    return _procesar


@pytest.fixture()
def usar_ia(monkeypatch):
    """usar_ia(ia_falsa(...)) cambia la IA para el resto del test."""

    def _usar(fake):
        monkeypatch.setattr(ai_service, "procesar_con_ia", fake)

    return _usar


def crear_tema(client, **data) -> int:
    body = {"titulo": "Laptop para programar", "seccion": "Hardware", "descripcion": "¿Cuál compro?", **data}
    r = client.post("/api/temas", json=body, auth=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()["id"]
