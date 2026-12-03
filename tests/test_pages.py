"""Páginas HTML: tienda (cliente) y panel de administración."""

from app import ai_service
from app.ai_service import AnalysisOutcome
from app.schemas import AnalysisResult
from tests.conftest import ADMIN


def fake_ia(**analisis):
    """Sustituto asíncrono de ai_service.procesar_con_ia que devuelve un análisis fijo."""

    async def _procesar(texto, producto=None, calificacion=None):
        return AnalysisOutcome(AnalysisResult(**analisis), None, "modelo-test")

    return _procesar


def crear_producto_admin(client, **data):
    form = {"name": "Taza", "description": "Cerámica", "price": "9,95", "image_url": "", **data}
    r = client.post("/admin/productos/nuevo", data=form, auth=ADMIN, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[3].split("?")[0])


# --------------------------------------------------------------------------- #
# Acceso
# --------------------------------------------------------------------------- #
def test_admin_requiere_credenciales(client):
    for url in ["/admin", "/admin/productos/nuevo"]:
        r = client.get(url)
        assert r.status_code == 401
        assert r.headers["www-authenticate"].startswith("Basic")
        assert client.get(url, auth=("admin", "mala")).status_code == 401
        assert client.get(url, auth=ADMIN).status_code == 200
    assert client.post("/admin/productos/nuevo", data={"name": "x"}).status_code == 401


def test_admin_abierto_sin_password(client, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD")
    r = client.get("/admin")
    assert r.status_code == 200
    assert "Panel sin contraseña" in r.text


def test_tienda_es_publica(client):
    assert client.get("/").status_code == 200
    assert client.get("/productos/12345").status_code == 404


# --------------------------------------------------------------------------- #
# Flujo completo: admin crea -> cliente opina -> admin ve el análisis
# --------------------------------------------------------------------------- #
def test_flujo_admin_y_cliente(client, monkeypatch):
    pid = crear_producto_admin(client)

    # El producto aparece en la tienda
    r = client.get("/")
    assert "Taza" in r.text and "$9.95" in r.text
    assert "/admin/productos" not in r.text  # la tienda no enlaza a la gestión

    # El cliente opina
    monkeypatch.setattr(
        ai_service,
        "procesar_con_ia",
        fake_ia(sentimiento="positivo", puntos_fuertes=["diseño bonito"], fallos=["asa pequeña"], confianza=0.9),
    )
    r = client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Bonita", "rating": "4"})
    assert r.status_code == 200
    assert "Gracias por tu opinión" in r.text
    assert "Bonita" in r.text
    # El cliente NO ve el análisis de la IA
    assert "diseño bonito" not in r.text
    assert "positivo" not in r.text
    assert "Resumen de opiniones" not in r.text

    # El administrador sí lo ve
    r = client.get(f"/admin/productos/{pid}", auth=ADMIN)
    assert r.status_code == 200
    assert "diseño bonito" in r.text and "asa pequeña" in r.text
    assert "Resumen de opiniones" in r.text

    r = client.get("/admin", auth=ADMIN)
    assert "Taza" in r.text and "diseño bonito" in r.text


def test_formulario_producto_con_errores(client):
    r = client.post("/admin/productos/nuevo", data={"name": "", "description": "", "price": "abc"}, auth=ADMIN)
    assert r.status_code == 422
    assert "El nombre es obligatorio" in r.text
    assert "precio válido" in r.text


def test_formulario_opinion_con_errores(client):
    pid = crear_producto_admin(client)
    r = client.post(f"/productos/{pid}/comentarios", data={"customer_name": "", "comment": ""})
    assert r.status_code == 422
    assert "Tu nombre es obligatorio" in r.text


def test_admin_elimina_comentario_y_producto(client):
    pid = crear_producto_admin(client)
    client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Spam"})
    cid = client.get(f"/api/products/{pid}/comments").json()[0]["id"]

    assert client.post(f"/admin/comentarios/{cid}/eliminar").status_code == 401
    r = client.post(f"/admin/comentarios/{cid}/eliminar", auth=ADMIN)
    assert r.status_code == 200 and "Opinión eliminada" in r.text
    assert client.get(f"/api/products/{pid}/comments").json() == []

    r = client.post(f"/admin/productos/{pid}/eliminar", auth=ADMIN)
    assert r.status_code == 200 and "Producto eliminado" in r.text
    assert client.get(f"/api/products/{pid}").status_code == 404


def test_admin_reanaliza_pendientes(client, monkeypatch):
    pid = crear_producto_admin(client)
    client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Bonita"})
    assert client.get(f"/api/products/{pid}").json()["sentiment_counts"]["pendiente"] == 1

    monkeypatch.setenv("GROQ_API_KEY", "clave-de-prueba")
    monkeypatch.setattr("app.routers.admin.PAUSA_IA_SEGUNDOS", 0)
    monkeypatch.setattr(
        ai_service,
        "procesar_con_ia",
        fake_ia(sentimiento="positivo", puntos_fuertes=[], fallos=[], confianza=0.9),
    )
    r = client.post("/admin/reanalizar-pendientes", data={"volver": f"/admin/productos/{pid}"}, auth=ADMIN)
    assert r.status_code == 200  # tras la redirección; la tarea en segundo plano ya terminó en TestClient
    assert client.get(f"/api/products/{pid}").json()["sentiment_counts"] == {
        "positivo": 1, "negativo": 0, "neutro": 0, "pendiente": 0,
    }
