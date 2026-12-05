"""Páginas HTML: foro público y panel de moderación."""

import asyncio

from app.services import foro
from tests.conftest import ADMIN, crear_tema, ia_caida, ia_falsa


def crear_tema_admin(client, **data) -> int:
    form = {"titulo": "Mejores juegos del año", "seccion": "Videojuegos", "descripcion": "Hagamos una lista", **data}
    r = client.post("/admin/temas/nuevo", data=form, auth=ADMIN, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[3].split("?")[0])


def publicar(client, tid, texto, autor="Ana", **kw):
    return client.post(f"/temas/{tid}/mensajes", data={"autor": autor, "texto": texto}, **kw)


# --------------------------------------------------------------------------- #
# Acceso
# --------------------------------------------------------------------------- #
def test_panel_requiere_credenciales(client):
    for url in ["/admin", "/admin/mensajes", "/admin/temas/nuevo", "/admin/estado"]:
        r = client.get(url)
        assert r.status_code == 401
        assert r.headers["www-authenticate"].startswith("Basic")
        assert client.get(url, auth=("admin", "mala")).status_code == 401
        assert client.get(url, auth=ADMIN).status_code == 200
    assert client.post("/admin/temas/nuevo", data={"titulo": "x"}).status_code == 401
    assert client.post("/admin/mensajes/1/aprobar").status_code == 401


def test_panel_abierto_sin_password(client, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD")
    r = client.get("/admin")
    assert r.status_code == 200
    assert "Panel sin contraseña" in r.text


def test_foro_es_publico(client):
    assert client.get("/").status_code == 200
    r = client.get("/temas/12345")
    assert r.status_code == 404 and "Página no encontrada" in r.text


# --------------------------------------------------------------------------- #
# Flujo completo en el foro
# --------------------------------------------------------------------------- #
def test_mensaje_aprobado_aparece_en_el_foro(client, usar_ia):
    tid = crear_tema_admin(client)
    r = client.get("/")
    assert "Mejores juegos del año" in r.text and "/admin/temas" not in r.text

    usar_ia(ia_falsa("aprobado"))
    r = publicar(client, tid, "Para mí Silksong", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith(f"/temas/{tid}?publicado=")

    r = client.get(r.headers["location"])
    assert "Tu mensaje pasó la moderación" in r.text
    assert "Para mí Silksong" in r.text


def test_mensaje_bloqueado_muestra_el_motivo_y_no_se_publica(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_falsa("bloqueado", ["lenguaje_ofensivo"], "Tu mensaje incluye un insulto dirigido a otro usuario."))
    r = publicar(client, tid, "Cállate, manco inútil", autor="Troll")
    assert r.status_code == 200
    assert "Tu mensaje no se publicó" in r.text
    assert "Tu mensaje incluye un insulto dirigido a otro usuario." in r.text
    assert "Lenguaje ofensivo" in r.text
    assert "Cállate, manco inútil</textarea>" in r.text  # el texto queda para corregirlo

    r = client.get(f"/temas/{tid}")
    assert "Cállate, manco inútil" not in r.text  # nadie más lo ve
    assert "Todavía no hay respuestas" in r.text


def test_mensaje_en_revision_si_la_ia_falla(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_caida())
    r = publicar(client, tid, "¿Alguien juega Valorant?")
    assert r.status_code == 200
    assert "Tu mensaje quedó en revisión" in r.text
    assert "¿Alguien juega Valorant?</textarea>" not in r.text  # ya está guardado, no hay que reenviarlo
    assert "¿Alguien juega Valorant?" not in client.get(f"/temas/{tid}").text


def test_formulario_mensaje_con_errores(client):
    tid = crear_tema_admin(client)
    r = publicar(client, tid, "", autor="")
    assert r.status_code == 422
    assert "Tu nombre es obligatorio" in r.text
    assert "El mensaje es obligatorio" in r.text


def test_formulario_tema_con_errores(client):
    r = client.post("/admin/temas/nuevo", data={"titulo": "a", "seccion": "", "descripcion": ""}, auth=ADMIN)
    assert r.status_code == 422
    assert "El título es obligatorio" in r.text
    assert "La sección es obligatoria" in r.text


# --------------------------------------------------------------------------- #
# Panel de moderación
# --------------------------------------------------------------------------- #
def test_panel_muestra_bloqueados_con_su_motivo(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_falsa("bloqueado", ["publicidad"], "Promociona la venta de cuentas.", 0.95))
    publicar(client, tid, "Vendo cuentas baratas, escríbeme al WhatsApp", autor="Vendedor")

    r = client.get("/admin", auth=ADMIN)
    assert "Resumen de moderación" in r.text
    assert "Vendo cuentas baratas" in r.text
    assert "Promociona la venta de cuentas." in r.text
    assert "Publicidad no deseada" in r.text
    assert "Confianza de la IA: 95%" in r.text

    r = client.get("/admin/mensajes?estado=bloqueado&categoria=publicidad", auth=ADMIN)
    assert "Vendo cuentas baratas" in r.text
    r = client.get("/admin/mensajes?estado=bloqueado&categoria=spam", auth=ADMIN)
    assert "Vendo cuentas baratas" not in r.text
    r = client.get(f"/admin/temas/{tid}", auth=ADMIN)
    assert "Vendo cuentas baratas" in r.text


def test_moderador_aprueba_y_bloquea_desde_el_panel(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_falsa("bloqueado", ["lenguaje_ofensivo"], "Parece un insulto."))
    publicar(client, tid, "Qué rabia ese jefe final")
    mid = client.get("/api/moderacion/mensajes", auth=ADMIN).json()[0]["id"]

    r = client.post(f"/admin/mensajes/{mid}/aprobar", data={"volver": "/admin/mensajes?estado=bloqueado"}, auth=ADMIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/mensajes?estado=bloqueado&aviso=aprobado"
    assert "Qué rabia ese jefe final" in client.get(f"/temas/{tid}").text
    assert "Decisión manual" in client.get("/admin/mensajes", auth=ADMIN).text

    r = client.post(f"/admin/mensajes/{mid}/bloquear", data={"categoria": "spam", "volver": "https://otro-sitio.com"}, auth=ADMIN, follow_redirects=False)
    assert r.headers["location"] == "/admin?aviso=bloqueado"  # nunca redirige fuera del panel
    assert "Qué rabia ese jefe final" not in client.get(f"/temas/{tid}").text


def test_remoderar_desde_el_panel(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_caida())
    publicar(client, tid, "Hola")
    mid = client.get("/api/moderacion/mensajes", auth=ADMIN).json()[0]["id"]
    usar_ia(ia_falsa("aprobado"))
    r = client.post(f"/admin/mensajes/{mid}/remoderar", data={"volver": "/admin/mensajes"}, auth=ADMIN)
    assert r.status_code == 200
    assert "La IA volvió a moderar el mensaje y lo aprobó" in r.text


def test_moderar_pendientes_en_segundo_plano(client, usar_ia, monkeypatch):
    tid = crear_tema_admin(client)
    usar_ia(ia_caida())
    publicar(client, tid, "Hola")
    publicar(client, tid, "Compra ya")
    assert client.get("/api/moderacion/resumen", auth=ADMIN).json()["estados"]["en_revision"] == 2

    monkeypatch.setenv("GROQ_API_KEY", "clave-de-prueba")
    monkeypatch.setattr("app.routers.admin.PAUSA_IA_SEGUNDOS", 0)
    usar_ia(ia_falsa("aprobado"))
    r = client.post("/admin/moderar-pendientes", data={"volver": "/admin"}, auth=ADMIN)
    assert r.status_code == 200  # tras la redirección; la tarea en segundo plano ya terminó en TestClient
    assert client.get("/api/moderacion/resumen", auth=ADMIN).json()["estados"] == {
        "publicado": 2, "bloqueado": 0, "en_revision": 0,
    }


def test_moderar_pendientes_sin_ia(client):
    r = client.post("/admin/moderar-pendientes", data={"volver": "/admin"}, auth=ADMIN)
    assert "La IA no está configurada" in r.text


def test_eliminar_mensaje_y_tema(client, usar_ia):
    tid = crear_tema_admin(client)
    usar_ia(ia_falsa("aprobado"))
    publicar(client, tid, "Spam viejo")
    mid = client.get("/api/moderacion/mensajes", auth=ADMIN).json()[0]["id"]

    r = client.post(f"/admin/mensajes/{mid}/eliminar", data={"volver": f"/admin/temas/{tid}"}, auth=ADMIN)
    assert r.status_code == 200 and "Mensaje eliminado" in r.text
    assert client.get(f"/api/temas/{tid}/mensajes").json() == []

    r = client.post(f"/admin/temas/{tid}/eliminar", auth=ADMIN)
    assert r.status_code == 200 and "Tema eliminado" in r.text
    assert client.get(f"/api/temas/{tid}").status_code == 404


def test_panel_se_actualiza_solo(client, usar_ia):
    tid = crear_tema(client)
    r = client.get("/admin", auth=ADMIN)
    assert "Actualización automática" in r.text and '"/admin/estado"' in r.text
    assert f"/admin/estado?tema={tid}" in client.get(f"/admin/temas/{tid}", auth=ADMIN).text

    antes = client.get("/admin/estado", auth=ADMIN).json()["version"]
    antes_tema = client.get(f"/admin/estado?tema={tid}", auth=ADMIN).json()["version"]
    assert client.get("/admin/estado", auth=ADMIN).json()["version"] == antes  # sin cambios, misma versión

    usar_ia(ia_falsa("bloqueado", ["spam"], "Spam."))
    publicar(client, tid, "spam")
    despues = client.get("/admin/estado", auth=ADMIN).json()["version"]
    assert despues != antes
    assert client.get(f"/admin/estado?tema={tid}", auth=ADMIN).json()["version"] != antes_tema

    mid = client.get("/api/moderacion/mensajes", auth=ADMIN).json()[0]["id"]
    client.post(f"/admin/mensajes/{mid}/aprobar", auth=ADMIN)
    assert client.get("/admin/estado", auth=ADMIN).json()["version"] != despues  # una decisión manual también cuenta


def test_mensaje_borrado_mientras_se_modera(client, usar_ia):
    """Si se borra un mensaje mientras la IA lo modera en segundo plano, la tarea no falla."""
    tid = crear_tema(client)
    usar_ia(ia_caida())
    publicar(client, tid, "Hola")
    mid = client.get("/api/moderacion/mensajes", auth=ADMIN).json()[0]["id"]

    async def ia_que_borra(texto, tema=None):
        client.post(f"/admin/mensajes/{mid}/eliminar", auth=ADMIN)
        return await ia_falsa()(texto, tema)

    usar_ia(ia_que_borra)
    asyncio.run(foro.remoderar_en_segundo_plano(mid))
    assert client.get("/api/moderacion/mensajes", auth=ADMIN).json() == []
