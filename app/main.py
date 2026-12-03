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
from app.routers import analysis, comments, pages, products
from app.services import ai_analyzer
from app.templating import templates

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if ai_analyzer.is_configured():
        logger.info("IA configurada con el modelo %s", ai_analyzer.get_model())
    else:
        logger.warning("GROQ_API_KEY no configurada: los comentarios quedarán como 'pendiente'.")
    yield


app = FastAPI(
    title="Simulador de e-commerce con análisis de opiniones por IA",
    description="Productos, comentarios de clientes y análisis de sentimiento con Groq.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(products.router)
app.include_router(comments.router)
app.include_router(analysis.router)
app.include_router(pages.router)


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
        "status": "ok" if db_ok else "error",
        "database": "ok" if db_ok else "error",
        "ai_configured": ai_analyzer.is_configured(),
        "model": ai_analyzer.get_model(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    path = request.url.path
    is_api = path.startswith("/api") or path in ("/health", "/docs", "/openapi.json")
    if exc.status_code == 404 and not is_api:
        return templates.TemplateResponse(request, "404.html", status_code=404)
    return await http_exception_handler(request, exc)
