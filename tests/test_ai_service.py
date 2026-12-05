"""Servicio de IA (app/ai_service.py) con clientes Groq y Gemini simulados (sin llamadas reales)."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from app import ai_service

RESPUESTA_BLOQUEO = json.dumps(
    {"decision": "Bloqueado", "categorias": ["Publicidad", "SPAM", "spam", "otra"], "motivo": "  Promociona  una tienda. ", "confianza": 92}
)
RESPUESTA_OK = json.dumps({"decision": "aprobado", "categorias": [], "motivo": "Cumple las normas.", "confianza": 0.95})


def procesar(*args, **kwargs):
    return asyncio.run(ai_service.procesar_con_ia(*args, **kwargs))


# --------------------------------------------------------------------------- #
# Configuración y selección de proveedor
# --------------------------------------------------------------------------- #
def test_proveedor_por_defecto_es_groq():
    assert ai_service.get_provider() == "groq"
    assert ai_service.get_model() == "llama-3.3-70b-versatile"
    assert ai_service.get_fallback_model() is None


def test_proveedor_gemini(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "Gemini")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    assert ai_service.get_provider() == "gemini"
    assert ai_service.get_model() == "gemini-3.5-flash"
    assert ai_service.get_fallback_model() == "gemini-3.5-flash-lite"
    assert ai_service.is_configured() is False
    out = procesar("x")
    assert not out.ok and "GEMINI_API_KEY" in out.error


def test_clave_de_ejemplo_cuenta_como_no_configurada(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "tu_clave_aqui")
    assert ai_service.is_configured() is False


def test_ai_api_key_generica(monkeypatch):
    """AI_API_KEY (nombre usado en la guía del curso) sirve para el proveedor activo."""
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("AI_API_KEY", "clave-generica")
    assert ai_service.is_configured() is True
    assert ai_service._get_api_key() == "clave-generica"
    monkeypatch.setenv("GEMINI_API_KEY", "clave-especifica")
    assert ai_service._get_api_key() == "clave-especifica"


def test_procesar_con_ia_es_asincrona():
    assert asyncio.iscoroutinefunction(ai_service.procesar_con_ia)


# --------------------------------------------------------------------------- #
# Groq (AsyncGroq simulado)
# --------------------------------------------------------------------------- #
class FakeGroq:
    def __init__(self, content=None, exc=None):
        self.content, self.exc, self.calls = content, exc, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


@pytest.fixture()
def groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "clave-de-prueba")

    def _usar(fake):
        monkeypatch.setattr(ai_service, "_get_groq_client", lambda key: fake)
        return fake

    return _usar


def test_groq_bloqueo_se_normaliza(groq, monkeypatch):
    fake = groq(FakeGroq(RESPUESTA_BLOQUEO))
    monkeypatch.setenv("GROQ_MODEL", "otro-modelo")

    out = procesar("Compra en mi tienda", tema="Laptops")
    assert out.ok
    assert out.result.decision == "bloqueado"
    assert out.result.categorias == ["publicidad", "spam"]  # sin duplicados ni categorías inventadas
    assert out.result.motivo == "Promociona una tienda."
    assert out.result.confianza == pytest.approx(0.92)
    assert out.model == "otro-modelo"

    call = fake.calls[0]
    assert call["model"] == "otro-modelo"
    assert call["response_format"] == {"type": "json_object"}
    assert call["messages"][0]["role"] == "system"
    assert "moderador" in call["messages"][0]["content"]
    assert "Tema del hilo donde se quiere publicar: Laptops" in call["messages"][1]["content"]
    assert "<mensaje>\nCompra en mi tienda\n</mensaje>" in call["messages"][1]["content"]


def test_groq_aprobado(groq):
    groq(FakeGroq(RESPUESTA_OK))
    out = procesar("Hola")
    assert out.ok and out.result.decision == "aprobado" and out.result.categorias == []


@pytest.mark.parametrize(
    "content, fragmento",
    [
        ("esto no es json", "JSON"),
        (json.dumps({"decision": "quizas", "categorias": [], "motivo": "x", "confianza": 0.5}), "esquema"),
        (json.dumps({"decision": "bloqueado", "categorias": [], "motivo": "x", "confianza": 0.5}), "esquema"),
        (json.dumps({"decision": "bloqueado", "categorias": ["spam"], "motivo": "", "confianza": 0.5}), "esquema"),
        (json.dumps({"decision": "aprobado"}), "esquema"),
    ],
)
def test_groq_respuesta_invalida(groq, content, fragmento):
    groq(FakeGroq(content))
    out = procesar("x")
    assert not out.ok
    assert fragmento in out.error


def test_groq_excepcion_no_rompe(groq):
    groq(FakeGroq(exc=RuntimeError("boom")))
    out = procesar("x")
    assert not out.ok and out.error


# --------------------------------------------------------------------------- #
# Gemini (client.aio simulado)
# --------------------------------------------------------------------------- #
def gemini_error(code: int, status: str = "ERROR") -> genai_errors.APIError:
    payload = {"error": {"code": code, "message": f"error {code}", "status": status}}
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, payload)


class FakeGemini:
    """Simula client.aio.models.generate_content; `por_modelo` mapea modelo -> texto o excepción."""

    def __init__(self, por_modelo):
        self.por_modelo, self.calls = por_modelo, []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate))

    async def _generate(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        res = self.por_modelo[model]
        if isinstance(res, Exception):
            raise res
        return SimpleNamespace(text=res)


@pytest.fixture()
def gemini(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

    def _usar(fake):
        monkeypatch.setattr(ai_service, "_get_gemini_client", lambda key: fake)
        return fake

    return _usar


def test_gemini_respuesta_valida(gemini):
    fake = gemini(FakeGemini({"gemini-3.5-flash": RESPUESTA_BLOQUEO}))
    out = procesar("Compra ya", tema="Consolas")
    assert out.ok
    assert out.result.decision == "bloqueado"
    assert out.model == "gemini-3.5-flash"

    call = fake.calls[0]
    assert call["config"].response_mime_type == "application/json"
    assert "moderador automático" in call["config"].system_instruction
    assert "<mensaje>" in call["contents"]
    # Los filtros de Gemini no deben impedir leer (y clasificar) mensajes ofensivos
    assert all(s.threshold.name == "BLOCK_NONE" for s in call["config"].safety_settings)


def test_gemini_usa_respaldo_si_esta_saturado(gemini):
    fake = gemini(FakeGemini({"gemini-3.5-flash": gemini_error(503, "UNAVAILABLE"), "gemini-3.5-flash-lite": RESPUESTA_OK}))
    out = procesar("x")
    assert out.ok
    assert out.model == "gemini-3.5-flash-lite"
    assert [c["model"] for c in fake.calls] == ["gemini-3.5-flash", "gemini-3.5-flash-lite"]


def test_gemini_cuota_agotada_usa_respaldo(gemini):
    fake = gemini(FakeGemini({"gemini-3.5-flash": gemini_error(429, "RESOURCE_EXHAUSTED"), "gemini-3.5-flash-lite": RESPUESTA_OK}))
    out = procesar("x")
    assert out.ok and out.model == "gemini-3.5-flash-lite"
    assert len(fake.calls) == 2


def test_gemini_pide_razonamiento_minimo(gemini):
    """Clasificar no necesita razonamiento largo: pedir el mínimo hace que responda mucho antes."""
    fake = gemini(FakeGemini({"gemini-3.5-flash": RESPUESTA_OK}))
    assert procesar("x").ok
    assert fake.calls[0]["config"].thinking_config.thinking_level.name == "MINIMAL"


def test_gemini_sin_soporte_de_razonamiento_repite_sin_el(gemini):
    class SinThinking(FakeGemini):
        async def _generate(self, *, model, contents, config):
            if config.thinking_config is not None:
                self.calls.append({"model": model, "contents": contents, "config": config})
                raise genai_errors.ClientError(400, {"error": {"code": 400, "message": "thinking_level is not supported", "status": "INVALID_ARGUMENT"}})
            return await super()._generate(model=model, contents=contents, config=config)

    fake = gemini(SinThinking({"gemini-3.5-flash": RESPUESTA_OK}))
    assert procesar("x").ok and procesar("y").ok
    # 1.ª llamada: con razonamiento (400) y sin él (OK); 2.ª: ya sin él directamente.
    assert [c["config"].thinking_config is None for c in fake.calls] == [False, True, True]


def test_gemini_modelo_sin_cuota_se_salta_un_rato(gemini, monkeypatch):
    """Tras un 429, los siguientes mensajes van directo al respaldo durante un minuto."""
    reloj = [1000.0]
    monkeypatch.setattr(ai_service.time, "monotonic", lambda: reloj[0])
    fake = gemini(FakeGemini({"gemini-3.5-flash": gemini_error(429, "RESOURCE_EXHAUSTED"), "gemini-3.5-flash-lite": RESPUESTA_OK}))

    assert procesar("x").model == "gemini-3.5-flash-lite"
    assert procesar("y").model == "gemini-3.5-flash-lite"
    assert [c["model"] for c in fake.calls] == ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]

    reloj[0] += ai_service.PAUSA_MODELO_SATURADO_SEGUNDOS + 1  # pasado el minuto, se vuelve a probar el principal
    fake.calls.clear()
    procesar("z")
    assert [c["model"] for c in fake.calls] == ["gemini-3.5-flash", "gemini-3.5-flash-lite"]


def test_gemini_ambos_sin_cuota(gemini):
    gemini(FakeGemini({"gemini-3.5-flash": gemini_error(429), "gemini-3.5-flash-lite": gemini_error(429)}))
    out = procesar("x")
    assert not out.ok and "límite de peticiones" in out.error


def test_gemini_ambos_saturados(gemini):
    gemini(FakeGemini({"gemini-3.5-flash": gemini_error(503), "gemini-3.5-flash-lite": gemini_error(503)}))
    out = procesar("x")
    assert not out.ok and "saturado" in out.error


@pytest.mark.parametrize(
    "code, fragmento",
    [(404, "no existe"), (403, "no es válida"), (400, "HTTP 400")],
)
def test_gemini_errores_de_cliente(gemini, code, fragmento):
    fake = gemini(FakeGemini({"gemini-3.5-flash": gemini_error(code)}))
    out = procesar("x")
    assert not out.ok and fragmento in out.error
    assert len(fake.calls) == 1  # un error de cliente no usa el respaldo


def test_gemini_error_de_red(gemini):
    gemini(FakeGemini({"gemini-3.5-flash": ConnectionError("sin red")}))
    out = procesar("x")
    assert not out.ok and "No se pudo conectar" in out.error


def test_gemini_respuesta_vacia(gemini):
    gemini(FakeGemini({"gemini-3.5-flash": ""}))
    out = procesar("x")
    assert not out.ok and "vacía" in out.error
