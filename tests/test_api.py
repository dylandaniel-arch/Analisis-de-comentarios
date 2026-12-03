import pytest

from app.schemas import AnalysisResult
from app import ai_service
from app.ai_service import AnalysisOutcome
from tests.conftest import ADMIN

PRODUCTO = {
    "name": "Auriculares",
    "description": "Bluetooth 5.3",
    "price": 49.99,
    "image_url": "https://example.com/a.jpg",
}


def crear_producto(client, **extra):
    r = client.post("/api/products", json={**PRODUCTO, **extra}, auth=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()


def fake_analyzer(resultados):
    """Devuelve análisis predefinidos en orden."""
    it = iter(resultados)

    async def _analyze(texto, producto=None, calificacion=None):
        return AnalysisOutcome(AnalysisResult(**next(it)), None, "modelo-test")

    return _analyze


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "online"
    assert body["ai_provider"] == "groq"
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


def test_crear_producto_por_api_requiere_admin(client):
    assert client.post("/api/products", json=PRODUCTO).status_code == 401
    assert client.post("/api/products", json=PRODUCTO, auth=("admin", "mala")).status_code == 401


@pytest.mark.parametrize(
    "cambios",
    [{"price": -1}, {"name": ""}, {"image_url": "javascript:alert(1)"}, {"description": "   "}],
)
def test_validacion_producto(client, cambios):
    r = client.post("/api/products", json={**PRODUCTO, **cambios}, auth=ADMIN)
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
        ai_service,
        "procesar_con_ia",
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

    assert client.post(f"/api/comments/{c['id']}/reanalyze").status_code == 401

    monkeypatch.setattr(
        ai_service,
        "procesar_con_ia",
        fake_analyzer([{"sentimiento": "positivo", "puntos_fuertes": ["genial"], "fallos": [], "confianza": 0.95}]),
    )
    r = client.post(f"/api/comments/{c['id']}/reanalyze", auth=ADMIN)
    assert r.status_code == 200
    assert r.json()["analysis"]["sentimiento"] == "positivo"
    assert r.json()["analysis"]["error"] is None


def test_analyze_sin_clave_devuelve_503(client):
    r = client.post("/api/analyze", json={"text": "Muy bueno"})
    assert r.status_code == 503
    assert r.json()["ok"] is False
