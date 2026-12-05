"""Lógica del foro: temas, mensajes y moderación (automática con IA y manual)."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from app import ai_service, models, schemas
from app.database import SessionLocal
from app.models import BLOQUEADO, CATEGORIAS, EN_REVISION, PUBLICADO

logger = logging.getLogger(__name__)

# Tiempo máximo que el autor espera la decisión de la IA antes de publicar. Si la IA no
# responde a tiempo (saturada, sin internet...), el mensaje queda «en revisión».
LIMITE_MODERACION_SEGUNDOS = 25.0
MOTIVO_MANUAL_APROBADO = "Aprobado por un moderador."
MOTIVO_MANUAL_BLOQUEADO = "Bloqueado por un moderador ({categoria})."


# --------------------------------------------------------------------------- #
# Temas
# --------------------------------------------------------------------------- #
def crear_tema(db: Session, data: schemas.TemaCreate) -> models.Tema:
    tema = models.Tema(titulo=data.titulo, seccion=data.seccion, descripcion=data.descripcion)
    db.add(tema)
    db.commit()
    db.refresh(tema)
    return tema


def listar_temas(db: Session) -> list[models.Tema]:
    stmt = select(models.Tema).options(selectinload(models.Tema.mensajes)).order_by(models.Tema.id.desc())
    return list(db.scalars(stmt))


def obtener_tema(db: Session, tema_id: int) -> models.Tema | None:
    stmt = select(models.Tema).options(selectinload(models.Tema.mensajes)).where(models.Tema.id == tema_id)
    return db.scalars(stmt).first()


def eliminar_tema(db: Session, tema: models.Tema) -> None:
    db.delete(tema)
    db.commit()


def publicados(tema: models.Tema) -> list[models.Mensaje]:
    return [m for m in tema.mensajes if m.estado == PUBLICADO]


# --------------------------------------------------------------------------- #
# Mensajes y moderación automática
# --------------------------------------------------------------------------- #
def obtener_mensaje(db: Session, mensaje_id: int) -> models.Mensaje | None:
    return db.get(models.Mensaje, mensaje_id)


def listar_mensajes(db: Session, estado: str | None = None, categoria: str | None = None) -> list[models.Mensaje]:
    stmt = select(models.Mensaje).options(selectinload(models.Mensaje.tema)).order_by(models.Mensaje.id.desc())
    if estado in models.ESTADOS:
        stmt = stmt.where(models.Mensaje.estado == estado)
    mensajes = list(db.scalars(stmt))
    if categoria in CATEGORIAS:
        mensajes = [m for m in mensajes if categoria in (m.categorias or [])]
    return mensajes


def mensajes_en_revision(db: Session) -> list[models.Mensaje]:
    stmt = select(models.Mensaje).where(models.Mensaje.estado == EN_REVISION).order_by(models.Mensaje.id)
    return list(db.scalars(stmt))


async def _moderar_con_ia(mensaje: models.Mensaje, titulo_tema: str, limite: float | None) -> ai_service.ModerationOutcome:
    llamada = ai_service.procesar_con_ia(mensaje.texto, tema=titulo_tema)
    if limite is None:
        return await llamada
    try:
        return await asyncio.wait_for(llamada, timeout=limite)
    except asyncio.TimeoutError:
        return ai_service.ModerationOutcome(None, "La IA tardó demasiado en responder.", ai_service.get_model())


def _aplicar(mensaje: models.Mensaje, outcome: ai_service.ModerationOutcome) -> None:
    mensaje.modelo = outcome.model
    mensaje.moderado_at = datetime.now()
    if outcome.result is not None:
        r = outcome.result
        mensaje.estado = PUBLICADO if r.decision == "aprobado" else BLOQUEADO
        mensaje.categorias = r.categorias
        mensaje.motivo = r.motivo
        mensaje.confianza = r.confianza
        mensaje.error = None
        mensaje.decision_manual = None
    elif mensaje.estado == EN_REVISION:
        # Sin decisión de la IA el mensaje NO se publica: queda retenido para revisarlo.
        mensaje.error = outcome.error
    # Si ya tenía una decisión, un reintento fallido no la cambia.


async def publicar_mensaje(
    db: Session, tema: models.Tema, data: schemas.MensajeCreate, *, sin_limite: bool = False
) -> models.Mensaje:
    """Filtra un mensaje ANTES de publicarlo.

    1. Se guarda «en revisión» (nunca se pierde, pero todavía no se ve en el foro).
    2. La IA decide: «aprobado» -> se publica; «bloqueado» -> no se publica y se guarda el motivo.
    3. Si la IA falla o tarda demasiado, sigue «en revisión» hasta que se vuelva a moderar.
    """
    mensaje = models.Mensaje(tema_id=tema.id, autor=data.autor, texto=data.texto, estado=EN_REVISION, categorias=[])
    db.add(mensaje)
    db.commit()

    limite = None if sin_limite else LIMITE_MODERACION_SEGUNDOS
    _aplicar(mensaje, await _moderar_con_ia(mensaje, tema.titulo, limite))
    db.commit()
    return mensaje


async def remoderar(db: Session, mensaje: models.Mensaje, limite: float | None = None) -> models.Mensaje:
    _aplicar(mensaje, await _moderar_con_ia(mensaje, mensaje.tema.titulo, limite))
    db.commit()
    return mensaje


async def remoderar_en_segundo_plano(mensaje_id: int) -> None:
    """Vuelve a moderar un mensaje con su propia sesión (para tareas en segundo plano)."""
    try:
        with SessionLocal() as db:
            mensaje = db.get(models.Mensaje, mensaje_id)
            if mensaje is not None:
                await remoderar(db, mensaje)
    except StaleDataError:
        logger.info("El mensaje %s se eliminó mientras se moderaba", mensaje_id)
    except Exception:  # noqa: BLE001
        logger.exception("Error moderando el mensaje %s en segundo plano", mensaje_id)


# --------------------------------------------------------------------------- #
# Moderación manual (moderador humano)
# --------------------------------------------------------------------------- #
def aprobar(db: Session, mensaje: models.Mensaje) -> models.Mensaje:
    mensaje.estado = PUBLICADO
    mensaje.decision_manual = PUBLICADO
    mensaje.error = None
    mensaje.categorias = []
    mensaje.motivo = MOTIVO_MANUAL_APROBADO
    db.commit()
    return mensaje


def bloquear(db: Session, mensaje: models.Mensaje, categoria: str) -> models.Mensaje:
    if categoria not in CATEGORIAS:
        categoria = "spam"
    mensaje.estado = BLOQUEADO
    mensaje.decision_manual = BLOQUEADO
    mensaje.error = None
    if categoria not in (mensaje.categorias or []):
        mensaje.categorias = [*(mensaje.categorias or []), categoria]
    mensaje.motivo = MOTIVO_MANUAL_BLOQUEADO.format(categoria=CATEGORIAS[categoria].lower())
    db.commit()
    return mensaje


def eliminar_mensaje(db: Session, mensaje: models.Mensaje) -> None:
    db.delete(mensaje)
    db.commit()


# --------------------------------------------------------------------------- #
# Estadísticas
# --------------------------------------------------------------------------- #
def conteo_estados(mensajes: list[models.Mensaje]) -> schemas.ConteoEstados:
    c = Counter(m.estado for m in mensajes)
    return schemas.ConteoEstados(publicado=c[PUBLICADO], bloqueado=c[BLOQUEADO], en_revision=c[EN_REVISION])


def conteo_categorias(mensajes: list[models.Mensaje]) -> schemas.ConteoCategorias:
    c = Counter(cat for m in mensajes if m.estado == BLOQUEADO for cat in (m.categorias or []))
    return schemas.ConteoCategorias(**{k: c[k] for k in CATEGORIAS})


def resumen(mensajes: list[models.Mensaje]) -> schemas.ResumenModeracion:
    estados = conteo_estados(mensajes)
    decididos = estados.publicado + estados.bloqueado
    return schemas.ResumenModeracion(
        total_mensajes=len(mensajes),
        estados=estados,
        categorias=conteo_categorias(mensajes),
        porcentaje_bloqueados=round(100 * estados.bloqueado / decididos, 1) if decididos else 0.0,
    )


def resumen_global(db: Session) -> schemas.ResumenModeracion:
    return resumen(list(db.scalars(select(models.Mensaje))))


def version_datos(db: Session, tema_id: int | None = None) -> str:
    """Huella de los datos: cambia si llega, se modera o se borra un mensaje (o un tema).

    El panel la consulta cada pocos segundos para actualizarse solo.
    """
    revision = case((models.Mensaje.estado == EN_REVISION, 1), else_=0)
    bloqueados = case((models.Mensaje.estado == BLOQUEADO, 1), else_=0)
    stmt = select(
        func.count(models.Mensaje.id),
        func.max(models.Mensaje.id),
        func.max(models.Mensaje.moderado_at),
        func.sum(revision),
        func.sum(bloqueados),
    )
    if tema_id is not None:
        stmt = stmt.where(models.Mensaje.tema_id == tema_id)
    total, ultimo, ultima_moderacion, en_revision, n_bloqueados = db.execute(stmt).one()
    temas = db.scalar(select(func.count(models.Tema.id)))
    return f"{temas}:{total}:{ultimo}:{ultima_moderacion}:{en_revision or 0}:{n_bloqueados or 0}"


# --------------------------------------------------------------------------- #
# Serialización
# --------------------------------------------------------------------------- #
def tema_out(t: models.Tema) -> schemas.TemaOut:
    pubs = publicados(t)
    return schemas.TemaOut(
        id=t.id,
        titulo=t.titulo,
        seccion=t.seccion,
        descripcion=t.descripcion,
        created_at=t.created_at,
        mensajes_publicados=len(pubs),
        ultimo_mensaje_at=max((m.created_at for m in pubs), default=None),
    )


def tema_detalle(t: models.Tema) -> schemas.TemaDetalle:
    return schemas.TemaDetalle(**tema_out(t).model_dump(), mensajes=[mensaje_publico(m) for m in publicados(t)])


def mensaje_publico(m: models.Mensaje) -> schemas.MensajePublico:
    return schemas.MensajePublico(id=m.id, autor=m.autor, texto=m.texto, created_at=m.created_at)


def mensaje_out(m: models.Mensaje) -> schemas.MensajeOut:
    return schemas.MensajeOut(
        id=m.id,
        tema_id=m.tema_id,
        autor=m.autor,
        texto=m.texto,
        created_at=m.created_at,
        moderacion=schemas.Moderacion(
            estado=m.estado,
            categorias=m.categorias or [],
            motivo=m.motivo,
            confianza=m.confianza,
            modelo=m.modelo,
            error=m.error if m.estado == EN_REVISION else None,
            moderado_at=m.moderado_at,
            decision_manual=m.decision_manual,
        ),
    )
