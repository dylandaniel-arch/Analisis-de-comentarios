import json
from types import SimpleNamespace

import pytest

from app.schemas import AnalysisResult
from app.services import ai_analyzer
from app.services.ai_analyzer import AnalysisOutcome

PRODUCTO = {
    "name": "Auriculares",
    "description": "Bluetooth 5.3",
    "price": 49.99,
    "image_url": "https://example.com/a.jpg",
}


def crear_producto(client, **extra):
    r = client.post("/api/products", json={**PRODUCTO, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def fake_analyzer(resultados):
    """Devuelve análisis predefinidos en orden."""
    it = iter(resultados)

    def _analyze(text, product_name=None, rating=None):
        return AnalysisOutcome(AnalysisResult(**next(it)), None, "modelo-test")

    return _analyze


# --------------------------------------------------------------------------- #
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["ai_configured"] is False
    assert body["model"] == "llama-3.3-70b-versatile"


def test_crear_y_listar_productos(client):
    p = crear_producto(client)
    assert p["price"] == 49.99
    assert p["comment_count"] == 0

    r = client.get("/api/products")
    assert r.status_code == 200
    assert [x["id"] for x in r.json()] == [p["id"]]

    r = client.get(f"/api/products/{p['id']}")
    assert r.status_code == 200
    assert r.json()["summary"]["total_comments"] == 0


@pytest.mark.parametrize(
    "cambios",
    [{"price": -1}, {"name": ""}, {"image_url": "javascript:alert(1)"}, {"description": "   "}],
)
def test_validacion_producto(client, cambios):
    r = client.post("/api/products", json={**PRODUCTO, **cambios})
    assert r.status_code == 422


def test_producto_inexistente(client):
    assert client.get("/api/products/999").status_code == 404
    assert client.post("/api/products/999/comments", json={"customer_name": "A", "comment": "x"}).status_code == 404


def test_comentario_sin_clave_queda_pendiente(client):
    p = crear_producto(client)
    r = client.post(f"/api/products/{p['id']}/comments", json={"customer_name": "Ana", "comment": "Me encanta", "rating": 5})
    assert r.status_code == 201
    a = r.json()["analysis"]
    assert a["sentimiento"] == "pendiente"
    assert "GROQ_API_KEY" in a["error"]

    detalle = client.get(f"/api/products/{p['id']}").json()
    assert detalle["summary"]["sentiment_counts"]["pendiente"] == 1
    assert detalle["average_rating"] == 5


def test_validacion_comentario(client):
    p = crear_producto(client)
    url = f"/api/products/{p['id']}/comments"
    assert client.post(url, json={"customer_name": "", "comment": "x"}).status_code == 422
    assert client.post(url, json={"customer_name": "A", "comment": "x", "rating": 6}).status_code == 422


def test_resumen_agregado(client, monkeypatch):
    monkeypatch.setattr(
        ai_analyzer,
        "analyze_text",
        fake_analyzer([
            {"sentimiento": "positivo", "puntos_fuertes": ["batería duradera", "buen sonido"], "fallos": [], "confianza": 0.9},
            {"sentimiento": "negativo", "puntos_fuertes": [], "fallos": ["Envío lento", "mala conexión"], "confianza": 0.8},
            {"sentimiento": "positivo", "puntos_fuertes": ["Bateria duradera."], "fallos": ["envío lento"], "confianza": 0.7},
            {"sentimiento": "neutro", "puntos_fuertes": [], "fallos": [], "confianza": 0.6},
        ]),
    )
    p = crear_producto(client)
    for i in range(4):
        r = client.post(f"/api/products/{p['id']}/comments", json={"customer_name": f"C{i}", "comment": "texto"})
        assert r.status_code == 201

    s = client.get(f"/api/products/{p['id']}").json()["summary"]
    assert s["sentiment_counts"] == {"positivo": 2, "negativo": 1, "neutro": 1, "pendiente": 0}
    assert s["top_strengths"][0] == {"text": "batería duradera", "mentions": 2}
    assert s["top_weaknesses"][0] == {"text": "Envío lento", "mentions": 2}

    comentarios = client.get(f"/api/products/{p['id']}/comments").json()
    assert len(comentarios) == 4
    assert comentarios[0]["analysis"]["sentimiento"] == "neutro"  # más reciente primero


def test_reanalizar_pendiente(client, monkeypatch):
    p = crear_producto(client)
    c = client.post(f"/api/products/{p['id']}/comments", json={"customer_name": "A", "comment": "Genial"}).json()
    assert c["analysis"]["sentimiento"] == "pendiente"

    monkeypatch.setattr(
        ai_analyzer,
        "analyze_text",
        fake_analyzer([{"sentimiento": "positivo", "puntos_fuertes": ["genial"], "fallos": [], "confianza": 0.95}]),
    )
    r = client.post(f"/api/comments/{c['id']}/reanalyze")
    assert r.status_code == 200
    assert r.json()["analysis"]["sentimiento"] == "positivo"
    assert r.json()["analysis"]["error"] is None


def test_analyze_sin_clave_devuelve_503(client):
    r = client.post("/api/analyze", json={"text": "Muy bueno"})
    assert r.status_code == 503
    assert r.json()["ok"] is False


# --------------------------------------------------------------------------- #
# Analizador: parseo y manejo de errores con un cliente Groq simulado
# --------------------------------------------------------------------------- #
class FakeGroq:
    def __init__(self, content=None, exc=None):
        self.content, self.exc, self.calls = content, exc, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


@pytest.fixture()
def con_clave(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "clave-de-prueba")


def test_analizador_respuesta_valida(con_clave, monkeypatch):
    fake = FakeGroq(json.dumps({"sentimiento": "Positivo", "puntos_fuertes": ["a", "A", " "], "fallos": None, "confianza": 85}))
    monkeypatch.setattr(ai_analyzer, "_get_client", lambda key: fake)
    monkeypatch.setenv("GROQ_MODEL", "otro-modelo")

    out = ai_analyzer.analyze_text("Me gusta", product_name="X", rating=4)
    assert out.ok
    assert out.result.sentimiento == "positivo"
    assert out.result.puntos_fuertes == ["a"]
    assert out.result.fallos == []
    assert out.result.confianza == pytest.approx(0.85)
    assert out.model == "otro-modelo"

    call = fake.calls[0]
    assert call["model"] == "otro-modelo"
    assert call["response_format"] == {"type": "json_object"}
    assert call["messages"][0]["role"] == "system"


@pytest.mark.parametrize(
    "content, fragmento",
    [
        ("esto no es json", "JSON"),
        (json.dumps({"sentimiento": "feliz", "puntos_fuertes": [], "fallos": [], "confianza": 0.5}), "esquema"),
        (json.dumps({"sentimiento": "positivo"}), "esquema"),
    ],
)
def test_analizador_respuesta_invalida(con_clave, monkeypatch, content, fragmento):
    monkeypatch.setattr(ai_analyzer, "_get_client", lambda key: FakeGroq(content))
    out = ai_analyzer.analyze_text("x")
    assert not out.ok
    assert fragmento in out.error


def test_analizador_excepcion_no_rompe(con_clave, monkeypatch):
    monkeypatch.setattr(ai_analyzer, "_get_client", lambda key: FakeGroq(exc=RuntimeError("boom")))
    out = ai_analyzer.analyze_text("x")
    assert not out.ok
    assert out.error


# --------------------------------------------------------------------------- #
# Páginas HTML
# --------------------------------------------------------------------------- #
def test_paginas_html(client):
    assert client.get("/").status_code == 200
    assert client.get("/productos/nuevo").status_code == 200
    assert client.get("/productos/12345").status_code == 404

    r = client.post(
        "/productos/nuevo",
        data={"name": "Taza", "description": "Cerámica", "price": "9,95", "image_url": ""},
        follow_redirects=False,
    )
    assert r.status_code == 303
    detalle_url = r.headers["location"]

    r = client.get(detalle_url)
    assert r.status_code == 200
    assert "Taza" in r.text and "$9.95" in r.text

    pid = detalle_url.split("/")[2].split("?")[0]
    r = client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Bonita", "rating": "4"})
    assert r.status_code == 200  # tras seguir la redirección
    assert "Bonita" in r.text
    assert "pendiente" in r.text


def test_formulario_con_errores(client):
    r = client.post("/productos/nuevo", data={"name": "", "description": "", "price": "abc"})
    assert r.status_code == 422
    assert "El nombre es obligatorio" in r.text
    assert "precio válido" in r.text
