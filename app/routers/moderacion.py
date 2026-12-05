"""API REST de moderación: probar la IA y acciones del moderador."""

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import ai_service, models, schemas
from app.database import get_db
from app.security import require_admin
from app.services import foro

router = APIRouter(tags=["moderación"])
admin_router = APIRouter(tags=["moderación"], dependencies=[Depends(require_admin)])


@router.post(
    "/api/moderar",
    response_model=schemas.ModerarResponse,
    summary="Moderar un texto suelto con IA (sin publicarlo)",
    responses={503: {"model": schemas.ModerarResponse, "description": "La IA no respondió"}},
)
async def moderar_texto(solicitud: schemas.ModerarRequest):
    outcome = await ai_service.procesar_con_ia(solicitud.texto, tema=solicitud.tema)
    body = schemas.ModerarResponse(ok=outcome.ok, moderacion=outcome.result, error=outcome.error, modelo=outcome.model)
    if not outcome.ok:
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=body.model_dump(mode="json"))
    return body


def _mensaje_or_404(db: Session, mensaje_id: int) -> models.Mensaje:
    mensaje = foro.obtener_mensaje(db, mensaje_id)
    if mensaje is None:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")
    return mensaje


@admin_router.get(
    "/api/moderacion/mensajes",
    response_model=list[schemas.MensajeOut],
    summary="Mensajes con su moderación, filtrables por estado y categoría (moderador)",
)
def listar_mensajes(
    estado: schemas.Estado | None = None,
    categoria: schemas.Categoria | None = None,
    db: Session = Depends(get_db),
):
    return [foro.mensaje_out(m) for m in foro.listar_mensajes(db, estado, categoria)]


@admin_router.get("/api/moderacion/resumen", response_model=schemas.ResumenModeracion, summary="Estadísticas de moderación (moderador)")
def resumen(db: Session = Depends(get_db)):
    return foro.resumen_global(db)


@admin_router.post("/api/mensajes/{mensaje_id}/aprobar", response_model=schemas.MensajeOut, summary="Aprobar y publicar un mensaje (moderador)")
def aprobar(mensaje_id: int, db: Session = Depends(get_db)):
    return foro.mensaje_out(foro.aprobar(db, _mensaje_or_404(db, mensaje_id)))


@admin_router.post("/api/mensajes/{mensaje_id}/bloquear", response_model=schemas.MensajeOut, summary="Bloquear un mensaje (moderador)")
def bloquear(mensaje_id: int, data: schemas.BloquearRequest = Body(default_factory=schemas.BloquearRequest), db: Session = Depends(get_db)):
    return foro.mensaje_out(foro.bloquear(db, _mensaje_or_404(db, mensaje_id), data.categoria))


@admin_router.post("/api/mensajes/{mensaje_id}/remoderar", response_model=schemas.MensajeOut, summary="Volver a moderar un mensaje con IA (moderador)")
async def remoderar(mensaje_id: int, db: Session = Depends(get_db)):
    return foro.mensaje_out(await foro.remoderar(db, _mensaje_or_404(db, mensaje_id)))
