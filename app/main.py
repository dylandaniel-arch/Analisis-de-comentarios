"""Punto de entrada de la aplicación FastAPI."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import SessionLocal, init_db
from app.routers import admin, moderacion, publico, temas
from app.security import admin_protegido
from app import ai_service
from app.templating import templates

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if ai_service.is_configured():
        logger.info("IA configurada: %s con el modelo %s", ai_service.provider_label(), ai_service.get_model())
    else:
        logger.warning("IA no configurada (%s): los mensajes quedarán 'en revisión'.", ai_service.provider_label())
    if not admin_protegido():
        logger.warning("ADMIN_PASSWORD no definida: el panel /admin no tiene contraseña.")
    yield


app = FastAPI(
    title="Moderador automático de comentarios en foros",
    description=(
        "Filtra los mensajes de un foro ANTES de publicarlos: detecta lenguaje ofensivo, spam o "
        "publicidad no deseada con IA (Google Gemini o Groq) y explica el motivo del bloqueo."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(temas.router)
app.include_router(moderacion.router)
app.include_router(moderacion.admin_router)
app.include_router(publico.router)
app.include_router(admin.router)


@app.get("/health", tags=["sistema"])
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        logger.exception("La base de datos no responde")
        db_ok = False

    body = {
        "status": "online" if db_ok else "error",
        "framework": "FastAPI",
        "database": "ok" if db_ok else "error",
        "ai_provider": ai_service.get_provider(),
        "ai_configured": ai_service.is_configured(),
        "model": ai_service.get_model(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    path = request.url.path
    is_api = path.startswith("/api") or path in ("/health", "/docs", "/openapi.json")
    if exc.status_code == 404 and not is_api:
        return templates.TemplateResponse(request, "404.html", status_code=404)
    return await http_exception_handler(request, exc)
