"""Análisis de texto suelto (útil para probar la IA)."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import schemas
from app import ai_service

router = APIRouter(prefix="/api", tags=["análisis"])


@router.post(
    "/analyze",
    response_model=schemas.AnalyzeResponse,
    responses={503: {"model": schemas.AnalyzeResponse, "description": "La IA no está disponible"}},
)
async def analyze(data: schemas.AnalyzeRequest):
    outcome = await ai_service.procesar_con_ia(data.text)
    body = schemas.AnalyzeResponse(ok=outcome.ok, analysis=outcome.result, error=outcome.error, model=outcome.model)
    if not outcome.ok:
        return JSONResponse(status_code=503, content=body.model_dump())
    return body
