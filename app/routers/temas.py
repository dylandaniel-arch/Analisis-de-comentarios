"""API REST del foro: temas y mensajes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.security import require_admin
from app.services import foro

router = APIRouter(tags=["foro"])


def _tema_or_404(db: Session, tema_id: int) -> models.Tema:
    tema = foro.obtener_tema(db, tema_id)
    if tema is None:
        raise HTTPException(status_code=404, detail="Tema no encontrado")
    return tema


@router.get("/api/temas", response_model=list[schemas.TemaOut], summary="Listar los temas del foro")
def listar_temas(db: Session = Depends(get_db)):
    return [foro.tema_out(t) for t in foro.listar_temas(db)]


@router.post(
    "/api/temas",
    response_model=schemas.TemaOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
    summary="Crear un tema (requiere credenciales de moderador)",
)
def crear_tema(data: schemas.TemaCreate, db: Session = Depends(get_db)):
    return foro.tema_out(foro.crear_tema(db, data))


@router.get("/api/temas/{tema_id}", response_model=schemas.TemaDetalle, summary="Tema con sus mensajes publicados")
def obtener_tema(tema_id: int, db: Session = Depends(get_db)):
    return foro.tema_detalle(_tema_or_404(db, tema_id))


@router.get(
    "/api/temas/{tema_id}/mensajes",
    response_model=list[schemas.MensajePublico],
    summary="Mensajes publicados de un tema (los bloqueados no se muestran)",
)
def listar_mensajes(tema_id: int, db: Session = Depends(get_db)):
    return [foro.mensaje_publico(m) for m in foro.publicados(_tema_or_404(db, tema_id))]


@router.post(
    "/api/temas/{tema_id}/mensajes",
    response_model=schemas.MensajeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar un mensaje: la IA lo modera ANTES de publicarlo",
    description=(
        "El mensaje se guarda y la IA decide si se publica. Revisa `moderacion.estado`: "
        "`publicado`, `bloqueado` (con `motivo` y `categorias`) o `en_revision` si la IA no respondió."
    ),
)
async def enviar_mensaje(tema_id: int, data: schemas.MensajeCreate, db: Session = Depends(get_db)):
    tema = _tema_or_404(db, tema_id)
    mensaje = await foro.publicar_mensaje(db, tema, data)
    return foro.mensaje_out(mensaje)
