"""Páginas HTML: tienda (cliente) y panel de administración."""

import asyncio

from app import ai_service
from app.ai_service import AnalysisOutcome
from app.schemas import AnalysisResult
from app.services import catalog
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


def test_opinion_se_guarda_antes_del_analisis(client, monkeypatch):
    """La tienda responde sin esperar a la IA: el análisis va en segundo plano y,
    aunque falle de forma inesperada, la opinión queda guardada como «pendiente»."""
    pid = crear_producto_admin(client)

    async def ia_rota(texto, producto=None, calificacion=None):
        raise RuntimeError("fallo inesperado")

    monkeypatch.setattr(ai_service, "procesar_con_ia", ia_rota)
    r = client.post(
        f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Bonita"}, follow_redirects=False
    )
    assert r.status_code == 303
    assert r.headers["location"] == f"/productos/{pid}?gracias=1#opiniones"
    comentarios = client.get(f"/api/products/{pid}/comments").json()
    assert len(comentarios) == 1
    assert comentarios[0]["analysis"]["sentimiento"] == "pendiente"
    assert catalog.EN_ANALISIS == set()  # la tarea terminó y liberó el comentario


def test_opinion_borrada_mientras_se_analiza(client, monkeypatch):
    """Si el administrador borra la opinión antes de que la IA termine, la tarea no falla."""
    pid = crear_producto_admin(client)
    client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Spam"})
    cid = client.get(f"/api/products/{pid}/comments").json()[0]["id"]

    async def ia_que_borra(texto, producto=None, calificacion=None):
        client.post(f"/admin/comentarios/{cid}/eliminar", auth=ADMIN)  # se borra a mitad del análisis
        return AnalysisOutcome(AnalysisResult(sentimiento="negativo", puntos_fuertes=[], fallos=[], confianza=0.9), None, "m")

    monkeypatch.setattr(ai_service, "procesar_con_ia", ia_que_borra)
    asyncio.run(catalog.analyze_in_background(cid))
    assert client.get(f"/api/products/{pid}/comments").json() == []
    assert catalog.EN_ANALISIS == set()


def test_panel_se_actualiza_solo(client, monkeypatch):
    pid = crear_producto_admin(client)
    assert client.get("/admin/estado").status_code == 401

    r = client.get("/admin", auth=ADMIN)
    assert "Actualización automática" in r.text and '"/admin/estado"' in r.text
    r = client.get(f"/admin/productos/{pid}", auth=ADMIN)
    assert f"/admin/estado?producto={pid}" in r.text

    antes = client.get("/admin/estado", auth=ADMIN).json()["version"]
    antes_producto = client.get(f"/admin/estado?producto={pid}", auth=ADMIN).json()["version"]
    assert client.get("/admin/estado", auth=ADMIN).json()["version"] == antes  # sin cambios, misma versión

    monkeypatch.setattr(
        ai_service, "procesar_con_ia", fake_ia(sentimiento="neutro", puntos_fuertes=[], fallos=[], confianza=0.5)
    )
    client.post(f"/productos/{pid}/comentarios", data={"customer_name": "Ana", "comment": "Normal"})

    assert client.get("/admin/estado", auth=ADMIN).json()["version"] != antes
    assert client.get(f"/admin/estado?producto={pid}", auth=ADMIN).json()["version"] != antes_producto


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
