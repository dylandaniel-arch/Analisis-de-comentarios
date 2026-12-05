"""Configuración de Jinja2 y filtros de plantilla."""

from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app import ai_service
from app.models import CATEGORIAS
from app.security import admin_protegido

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

ESTADOS_TEXTO = {"publicado": "Publicado", "bloqueado": "Bloqueado", "en_revision": "En revisión"}
ESTADOS_ICONO = {"publicado": "✅", "bloqueado": "🚫", "en_revision": "⏳"}
CATEGORIAS_ICONO = {"lenguaje_ofensivo": "🤬", "spam": "📨", "publicidad": "📢"}


def fecha(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def pct(part: int, total: int) -> float:
    return round(100 * part / total, 1) if total else 0.0


def version_estatico(nombre: str) -> str:
    """Huella del archivo (fecha de modificación) para la URL: si el CSS cambia, la URL
    cambia y el navegador descarga la versión nueva en lugar de usar la de su caché."""
    try:
        return str(int((STATIC_DIR / nombre).stat().st_mtime))
    except OSError:
        return "0"


def inicial(nombre: str) -> str:
    return (nombre.strip()[:1] or "?").upper()


templates.env.filters.update(fecha=fecha, inicial=inicial)
templates.env.globals.update(
    pct=pct,
    version_estatico=version_estatico,
    CATEGORIAS=CATEGORIAS,
    CATEGORIAS_ICONO=CATEGORIAS_ICONO,
    ESTADOS_TEXTO=ESTADOS_TEXTO,
    ESTADOS_ICONO=ESTADOS_ICONO,
    ia_configurada=ai_service.is_configured,
    modelo_ia=ai_service.get_model,
    modelo_respaldo_ia=ai_service.get_fallback_model,
    proveedor_ia=ai_service.provider_label,
    admin_protegido=admin_protegido,
)
