"""API REST: temas, envío de mensajes con moderación previa y acciones del moderador."""

import asyncio

import pytest

from app.schemas import ModeracionIA
from app.services import foro
from tests.conftest import ADMIN, crear_tema, ia_caida, ia_falsa


def enviar(client, tema_id, texto="Hola a todos", autor="Ana"):
    r = client.post(f"/api/temas/{tema_id}/mensajes", json={"autor": autor, "texto": texto})
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# Sistema
# --------------------------------------------------------------------------- #
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "online"
    assert body["framework"] == "FastAPI"
    assert body["database"] == "ok"
    assert body["ai_configured"] is False


def test_docs_disponible(client):
    assert client.get("/docs").status_code == 200
    rutas = client.get("/openapi.json").json()["paths"]
    for ruta in ["/api/temas", "/api/temas/{tema_id}/mensajes", "/api/moderar", "/api/moderacion/mensajes"]:
        assert ruta in rutas


# --------------------------------------------------------------------------- #
# Temas
# --------------------------------------------------------------------------- #
def test_crear_tema_requiere_moderador(client):
    body = {"titulo": "Tema", "seccion": "Hardware", "descripcion": "x"}
    assert client.post("/api/temas", json=body).status_code == 401
    assert client.post("/api/temas", json=body, auth=("admin", "mala")).status_code == 401
    assert client.post("/api/temas", json=body, auth=ADMIN).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"titulo": "ab", "seccion": "Hardware", "descripcion": "x"},  # título muy corto
        {"titulo": "Tema válido", "seccion": "", "descripcion": "x"},
        {"titulo": "Tema válido", "seccion": "Hardware"},  # falta la descripción
    ],
)
def test_crear_tema_validacion(client, body):
    assert client.post("/api/temas", json=body, auth=ADMIN).status_code == 422


def test_listar_y_obtener_temas(client):
    tid = crear_tema(client)
    lista = client.get("/api/temas").json()
    assert [t["id"] for t in lista] == [tid]
    assert lista[0]["mensajes_publicados"] == 0
    assert client.get(f"/api/temas/{tid}").json()["titulo"] == "Laptop para programar"
    assert client.get("/api/temas/999").status_code == 404
    assert client.get("/api/temas/999/mensajes").status_code == 404


# --------------------------------------------------------------------------- #
# Enviar mensajes: la IA decide ANTES de publicar
# --------------------------------------------------------------------------- #
def test_mensaje_aprobado_se_publica(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_falsa("aprobado", motivo="Cumple las normas."))
    m = enviar(client, tid, "Yo uso una con 16 GB de RAM")
    assert m["moderacion"]["estado"] == "publicado"
    assert m["moderacion"]["categorias"] == []
    assert m["moderacion"]["modelo"] == "modelo-test"

    publicados = client.get(f"/api/temas/{tid}/mensajes").json()
    assert [p["texto"] for p in publicados] == ["Yo uso una con 16 GB de RAM"]
    assert "moderacion" not in publicados[0]  # el público no ve datos de moderación
    assert client.get(f"/api/temas/{tid}").json()["mensajes_publicados"] == 1


def test_mensaje_bloqueado_no_se_publica_y_explica_el_motivo(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_falsa("bloqueado", ["publicidad", "spam"], "Tu mensaje promociona una tienda.", 0.97))
    m = enviar(client, tid, "Compra en mi tienda!!!")
    mod = m["moderacion"]
    assert mod["estado"] == "bloqueado"
    assert mod["categorias"] == ["publicidad", "spam"]
    assert mod["motivo"] == "Tu mensaje promociona una tienda."
    assert mod["confianza"] == pytest.approx(0.97)

    assert client.get(f"/api/temas/{tid}/mensajes").json() == []
    detalle = client.get(f"/api/temas/{tid}").json()
    assert detalle["mensajes"] == [] and detalle["mensajes_publicados"] == 0


def test_si_la_ia_falla_el_mensaje_queda_en_revision(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_caida("No se pudo conectar con la API de Gemini."))
    m = enviar(client, tid)
    assert m["moderacion"]["estado"] == "en_revision"
    assert "No se pudo conectar" in m["moderacion"]["error"]
    assert client.get(f"/api/temas/{tid}/mensajes").json() == []  # nunca se publica sin moderar


def test_sin_ia_configurada_queda_en_revision(client):
    """Sin clave de IA la app funciona igual: el mensaje se guarda y queda retenido."""
    tid = crear_tema(client)
    m = enviar(client, tid)
    assert m["moderacion"]["estado"] == "en_revision"
    assert "no está configurada" in m["moderacion"]["error"]


def test_si_la_ia_tarda_demasiado_queda_en_revision(client, usar_ia, monkeypatch):
    tid = crear_tema(client)
    monkeypatch.setattr(foro, "LIMITE_MODERACION_SEGUNDOS", 0.05)

    async def ia_lenta(texto, tema=None):
        await asyncio.sleep(5)

    usar_ia(ia_lenta)
    m = enviar(client, tid)
    assert m["moderacion"]["estado"] == "en_revision"
    assert "tardó demasiado" in m["moderacion"]["error"]


def test_la_ia_recibe_el_titulo_del_tema(client, usar_ia):
    tid = crear_tema(client, titulo="¿Vale la pena la Switch 2?")
    recibido = {}

    async def ia_espia(texto, tema=None):
        recibido.update(texto=texto, tema=tema)
        return await ia_falsa()(texto, tema)

    usar_ia(ia_espia)
    enviar(client, tid, "Sí, la recomiendo")
    assert recibido == {"texto": "Sí, la recomiendo", "tema": "¿Vale la pena la Switch 2?"}


@pytest.mark.parametrize(
    "body",
    [{"autor": "", "texto": "hola"}, {"autor": "Ana", "texto": "   "}, {"autor": "Ana", "texto": "x" * 2001}, {"autor": "Ana"}],
)
def test_mensaje_validacion(client, body):
    tid = crear_tema(client)
    assert client.post(f"/api/temas/{tid}/mensajes", json=body).status_code == 422


def test_mensaje_en_tema_inexistente(client):
    assert client.post("/api/temas/999/mensajes", json={"autor": "Ana", "texto": "x"}).status_code == 404


# --------------------------------------------------------------------------- #
# /api/moderar (probar la IA sin publicar)
# --------------------------------------------------------------------------- #
def test_moderar_texto(client, usar_ia):
    usar_ia(ia_falsa("bloqueado", ["lenguaje_ofensivo"], "Incluye un insulto."))
    r = client.post("/api/moderar", json={"texto": "eres un idiota", "tema": "Juegos"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["moderacion"]["decision"] == "bloqueado"
    assert body["moderacion"]["categorias"] == ["lenguaje_ofensivo"]
    assert client.get("/api/moderacion/mensajes", auth=ADMIN).json() == []  # no se guardó nada


def test_moderar_texto_ia_caida(client, usar_ia):
    usar_ia(ia_caida("Gemini está saturado en este momento (HTTP 503)."))
    r = client.post("/api/moderar", json={"texto": "hola"})
    assert r.status_code == 503
    assert r.json()["ok"] is False and "saturado" in r.json()["error"]


def test_moderar_texto_validacion(client):
    assert client.post("/api/moderar", json={"texto": ""}).status_code == 422


# --------------------------------------------------------------------------- #
# Acciones del moderador (API)
# --------------------------------------------------------------------------- #
def test_api_de_moderacion_requiere_moderador(client):
    for url in ["/api/moderacion/mensajes", "/api/moderacion/resumen"]:
        assert client.get(url).status_code == 401
    for url in ["/api/mensajes/1/aprobar", "/api/mensajes/1/bloquear", "/api/mensajes/1/remoderar"]:
        assert client.post(url).status_code == 401


def test_listar_filtrar_y_resumen(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_falsa("aprobado"))
    enviar(client, tid, "bien")
    usar_ia(ia_falsa("bloqueado", ["spam"], "Es spam."))
    enviar(client, tid, "spam")
    usar_ia(ia_falsa("bloqueado", ["lenguaje_ofensivo"], "Insulta."))
    enviar(client, tid, "insulto")
    usar_ia(ia_caida())
    enviar(client, tid, "sin ia")

    todos = client.get("/api/moderacion/mensajes", auth=ADMIN).json()
    assert [m["texto"] for m in todos] == ["sin ia", "insulto", "spam", "bien"]  # más recientes primero
    bloqueados = client.get("/api/moderacion/mensajes?estado=bloqueado", auth=ADMIN).json()
    assert {m["texto"] for m in bloqueados} == {"spam", "insulto"}
    spam = client.get("/api/moderacion/mensajes?estado=bloqueado&categoria=spam", auth=ADMIN).json()
    assert [m["texto"] for m in spam] == ["spam"]
    assert client.get("/api/moderacion/mensajes?estado=raro", auth=ADMIN).status_code == 422

    resumen = client.get("/api/moderacion/resumen", auth=ADMIN).json()
    assert resumen["total_mensajes"] == 4
    assert resumen["estados"] == {"publicado": 1, "bloqueado": 2, "en_revision": 1}
    assert resumen["categorias"] == {"lenguaje_ofensivo": 1, "spam": 1, "publicidad": 0}
    assert resumen["porcentaje_bloqueados"] == pytest.approx(66.7)


def test_moderador_aprueba_bloquea_y_remodera(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_falsa("bloqueado", ["lenguaje_ofensivo"], "Parece un insulto."))
    mid = enviar(client, tid, "Qué juego tan malo, me dio rabia")["id"]

    # Falso positivo: el moderador lo aprueba y se publica
    m = client.post(f"/api/mensajes/{mid}/aprobar", auth=ADMIN).json()
    assert m["moderacion"]["estado"] == "publicado"
    assert m["moderacion"]["decision_manual"] == "publicado"
    assert m["moderacion"]["categorias"] == []
    assert len(client.get(f"/api/temas/{tid}/mensajes").json()) == 1

    # El moderador lo vuelve a bloquear por publicidad
    m = client.post(f"/api/mensajes/{mid}/bloquear", json={"categoria": "publicidad"}, auth=ADMIN).json()
    assert m["moderacion"]["estado"] == "bloqueado"
    assert m["moderacion"]["categorias"] == ["publicidad"]
    assert "moderador" in m["moderacion"]["motivo"]
    assert client.get(f"/api/temas/{tid}/mensajes").json() == []

    # Volver a moderar con IA borra la decisión manual
    usar_ia(ia_falsa("aprobado"))
    m = client.post(f"/api/mensajes/{mid}/remoderar", auth=ADMIN).json()
    assert m["moderacion"]["estado"] == "publicado"
    assert m["moderacion"]["decision_manual"] is None

    assert client.post("/api/mensajes/999/aprobar", auth=ADMIN).status_code == 404


def test_reintento_fallido_no_cambia_una_decision_previa(client, usar_ia):
    tid = crear_tema(client)
    usar_ia(ia_falsa("bloqueado", ["spam"], "Es spam."))
    mid = enviar(client, tid)["id"]
    usar_ia(ia_caida())
    m = client.post(f"/api/mensajes/{mid}/remoderar", auth=ADMIN).json()
    assert m["moderacion"]["estado"] == "bloqueado"  # sigue bloqueado, no se publica por un error


# --------------------------------------------------------------------------- #
# Validación del JSON de la IA (Pydantic)
# --------------------------------------------------------------------------- #
def test_esquema_normaliza_la_respuesta():
    r = ModeracionIA.model_validate(
        {"decision": "Rechazado", "categorias": ["Lenguaje Ofensivo", "insultos", "Publicidad no deseada"], "motivo": " Insulta ", "confianza": 80}
    )
    assert r.decision == "bloqueado"
    assert r.categorias == ["lenguaje_ofensivo", "publicidad"]
    assert r.motivo == "Insulta"
    assert r.confianza == pytest.approx(0.8)


def test_esquema_aprobado_limpia_categorias_y_pone_motivo():
    r = ModeracionIA.model_validate({"decision": "approved", "categorias": ["spam"], "motivo": None, "confianza": 0.9})
    assert r.decision == "aprobado" and r.categorias == [] and r.motivo


@pytest.mark.parametrize(
    "data",
    [
        {"decision": "bloqueado", "categorias": [], "motivo": "x", "confianza": 0.9},       # sin categoría
        {"decision": "bloqueado", "categorias": ["inventada"], "motivo": "x", "confianza": 0.9},
        {"decision": "bloqueado", "categorias": ["spam"], "motivo": "  ", "confianza": 0.9},  # sin motivo
        {"decision": "tal vez", "categorias": [], "motivo": "x", "confianza": 0.9},
        {"decision": "aprobado", "categorias": [], "motivo": "x", "confianza": 7.5e3},
    ],
)
def test_esquema_rechaza_respuestas_incoherentes(data):
    with pytest.raises(ValueError):
        ModeracionIA.model_validate(data)
