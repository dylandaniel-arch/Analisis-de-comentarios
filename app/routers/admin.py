"""Panel del moderador: estadísticas, cola de moderación, temas y decisiones manuales."""

import asyncio
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import ai_service, models, schemas
from app.database import SessionLocal, get_db
from app.forms import TEMA_ERRORS, form_errors
from app.security import require_admin
from app.services import foro
from app.templating import templates

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=[Depends(require_admin)])

NOTICES = {
    "tema-creado": ("success", "Tema creado. Ya aparece en el foro."),
    "tema-eliminado": ("success", "Tema eliminado junto con sus mensajes."),
    "aprobado": ("success", "Mensaje aprobado: ya está publicado en el foro."),
    "bloqueado": ("success", "Mensaje bloqueado: ya no se ve en el foro."),
    "eliminado": ("success", "Mensaje eliminado."),
    "moderando": ("info", "Moderando con IA los mensajes en revisión. Los resultados aparecerán solos en esta página."),
    "ya-moderando": ("info", "Ya hay una moderación en curso. Los resultados aparecerán solos en esta página."),
    "sin-revision": ("success", "No hay mensajes en revisión."),
    "ia-no-configurada": ("warning", "La IA no está configurada: revisa las variables del archivo .env."),
    "ia-publicado": ("success", "La IA volvió a moderar el mensaje y lo aprobó: está publicado."),
    "ia-bloqueado": ("success", "La IA volvió a moderar el mensaje y lo bloqueó."),
    "ia-en_revision": ("warning", "La IA no respondió: el mensaje sigue en revisión. Inténtalo de nuevo en unos minutos."),
}
FILTROS_ESTADO = [("", "Todos"), ("bloqueado", "Bloqueados"), ("en_revision", "En revisión"), ("publicado", "Publicados")]

# Pausa entre llamadas para no superar el límite de peticiones por minuto.
PAUSA_IA_SEGUNDOS = 1.0
_lock = asyncio.Lock()


def moderacion_en_curso() -> bool:
    return _lock.locked()


async def _moderar_pendientes_job() -> None:
    if _lock.locked():
        return
    async with _lock:
        try:
            with SessionLocal() as db:
                for mensaje in foro.mensajes_en_revision(db):
                    await foro.remoderar(db, mensaje)
                    await asyncio.sleep(PAUSA_IA_SEGUNDOS)
        except Exception:  # noqa: BLE001
            logger.exception("Error moderando los mensajes en revisión")


def _notice(aviso: str | None):
    return NOTICES.get(aviso or "")


def _volver(volver: str, aviso: str) -> RedirectResponse:
    """Redirige a una página del panel (nunca fuera de /admin) con un aviso."""
    destino = volver if volver.startswith("/admin") else "/admin"
    ancla = ""
    if "#" in destino:
        destino, ancla = destino.split("#", 1)
        ancla = "#" + ancla
    sep = "&" if "?" in destino else "?"
    return RedirectResponse(url=f"{destino}{sep}aviso={aviso}{ancla}", status_code=303)


def _version(db: Session, tema_id: int | None = None) -> str:
    return f"{foro.version_datos(db, tema_id)}:{int(moderacion_en_curso())}"


def _tema_or_404(db: Session, tema_id: int) -> models.Tema:
    tema = foro.obtener_tema(db, tema_id)
    if tema is None:
        raise HTTPException(status_code=404, detail="Tema no encontrado")
    return tema


def _mensaje_or_404(db: Session, mensaje_id: int) -> models.Mensaje:
    mensaje = foro.obtener_mensaje(db, mensaje_id)
    if mensaje is None:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")
    return mensaje


def _filas_temas(temas: list[models.Tema]) -> list[dict]:
    return [{"tema": foro.tema_out(t), "conteo": foro.conteo_estados(t.mensajes)} for t in temas]


# --------------------------------------------------------------------------- #
# Actualización automática
# --------------------------------------------------------------------------- #
@router.get("/estado")
def estado(db: Session = Depends(get_db), tema: int | None = None):
    """Versión actual de los datos; las páginas del panel la consultan y se recargan solas si cambia."""
    return JSONResponse({"version": _version(db, tema)}, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------- #
# Resumen
# --------------------------------------------------------------------------- #
@router.get("", response_class=HTMLResponse)
def resumen(request: Request, db: Session = Depends(get_db), aviso: str | None = None):
    temas = foro.listar_temas(db)
    return templates.TemplateResponse(
        request,
        "admin/dashboard.html",
        {
            "resumen": foro.resumen_global(db),
            "recientes": [foro.mensaje_out(m) for m in foro.listar_mensajes(db, models.BLOQUEADO)[:5]],
            "titulos": {t.id: t.titulo for t in temas},
            "filas": _filas_temas(temas),
            "notice": _notice(aviso),
            "moderando": moderacion_en_curso(),
            "estado_url": "/admin/estado",
            "version": _version(db),
        },
    )


@router.post("/moderar-pendientes")
def moderar_pendientes(background_tasks: BackgroundTasks, db: Session = Depends(get_db), volver: str = Form("/admin")):
    if not ai_service.is_configured():
        aviso = "ia-no-configurada"
    elif moderacion_en_curso():
        aviso = "ya-moderando"
    elif not foro.mensajes_en_revision(db):
        aviso = "sin-revision"
    else:
        background_tasks.add_task(_moderar_pendientes_job)
        aviso = "moderando"
    return _volver(volver, aviso)


# --------------------------------------------------------------------------- #
# Cola de moderación
# --------------------------------------------------------------------------- #
@router.get("/mensajes", response_class=HTMLResponse)
def cola(
    request: Request,
    db: Session = Depends(get_db),
    estado: str = "",
    categoria: str = "",
    aviso: str | None = None,
):
    estado = estado if estado in models.ESTADOS else ""
    categoria = categoria if categoria in models.CATEGORIAS else ""
    mensajes = foro.listar_mensajes(db, estado or None, categoria or None)
    filtros = {k: v for k, v in (("estado", estado), ("categoria", categoria)) if v}
    return templates.TemplateResponse(
        request,
        "admin/mensajes.html",
        {
            "mensajes": [foro.mensaje_out(m) for m in mensajes],
            "titulos": {m.tema_id: m.tema.titulo for m in mensajes},
            "estado": estado,
            "categoria": categoria,
            "filtros_estado": FILTROS_ESTADO,
            "conteo": foro.conteo_estados(foro.listar_mensajes(db)),
            "volver": "/admin/mensajes" + (f"?{urlencode(filtros)}" if filtros else ""),
            "notice": _notice(aviso),
            "moderando": moderacion_en_curso(),
            "estado_url": "/admin/estado",
            "version": _version(db),
        },
    )


# --------------------------------------------------------------------------- #
# Temas
# --------------------------------------------------------------------------- #
@router.get("/temas/nuevo", response_class=HTMLResponse)
def nuevo_tema_form(request: Request):
    return templates.TemplateResponse(request, "admin/tema_form.html", {"data": {}, "errors": {}})


@router.post("/temas/nuevo", response_class=HTMLResponse)
def crear_tema(
    request: Request,
    db: Session = Depends(get_db),
    titulo: str = Form(""),
    seccion: str = Form(""),
    descripcion: str = Form(""),
):
    data = {"titulo": titulo, "seccion": seccion, "descripcion": descripcion}
    try:
        payload = schemas.TemaCreate(**data)
    except ValidationError as exc:
        return templates.TemplateResponse(
            request, "admin/tema_form.html", {"data": data, "errors": form_errors(exc, TEMA_ERRORS)}, status_code=422
        )
    tema = foro.crear_tema(db, payload)
    return RedirectResponse(url=f"/admin/temas/{tema.id}?aviso=tema-creado", status_code=303)


@router.get("/temas/{tema_id}", response_class=HTMLResponse)
def ver_tema(request: Request, tema_id: int, db: Session = Depends(get_db), aviso: str | None = None):
    tema = _tema_or_404(db, tema_id)
    return templates.TemplateResponse(
        request,
        "admin/tema.html",
        {
            "tema": foro.tema_out(tema),
            "mensajes": [foro.mensaje_out(m) for m in reversed(tema.mensajes)],
            "resumen": foro.resumen(tema.mensajes),
            "volver": f"/admin/temas/{tema.id}",
            "notice": _notice(aviso),
            "moderando": moderacion_en_curso(),
            "estado_url": f"/admin/estado?tema={tema.id}",
            "version": _version(db, tema.id),
        },
    )


@router.post("/temas/{tema_id}/eliminar")
def eliminar_tema(tema_id: int, db: Session = Depends(get_db)):
    foro.eliminar_tema(db, _tema_or_404(db, tema_id))
    return RedirectResponse(url="/admin?aviso=tema-eliminado", status_code=303)


# --------------------------------------------------------------------------- #
# Decisiones sobre un mensaje
# --------------------------------------------------------------------------- #
@router.post("/mensajes/{mensaje_id}/aprobar")
def aprobar(mensaje_id: int, db: Session = Depends(get_db), volver: str = Form("/admin/mensajes")):
    foro.aprobar(db, _mensaje_or_404(db, mensaje_id))
    return _volver(volver, "aprobado")


@router.post("/mensajes/{mensaje_id}/bloquear")
def bloquear(
    mensaje_id: int,
    db: Session = Depends(get_db),
    categoria: str = Form("spam"),
    volver: str = Form("/admin/mensajes"),
):
    foro.bloquear(db, _mensaje_or_404(db, mensaje_id), categoria)
    return _volver(volver, "bloqueado")


@router.post("/mensajes/{mensaje_id}/remoderar")
async def remoderar(mensaje_id: int, db: Session = Depends(get_db), volver: str = Form("/admin/mensajes")):
    mensaje = await foro.remoderar(db, _mensaje_or_404(db, mensaje_id))
    return _volver(f"{volver}#m-{mensaje.id}", f"ia-{mensaje.estado}")


@router.post("/mensajes/{mensaje_id}/eliminar")
def eliminar(mensaje_id: int, db: Session = Depends(get_db), volver: str = Form("/admin/mensajes")):
    foro.eliminar_mensaje(db, _mensaje_or_404(db, mensaje_id))
    return _volver(volver, "eliminado")
