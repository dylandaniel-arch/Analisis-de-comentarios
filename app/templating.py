"""Configuración de Jinja2 y filtros de plantilla."""

from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.security import admin_protegido
from app import ai_service

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def money(value: float) -> str:
    return f"${value:,.2f}"


def stars(value: float | None) -> str:
    if value is None:
        return ""
    full = max(0, min(5, int(round(value))))
    return "★" * full + "☆" * (5 - full)


def fecha(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def pct(part: int, total: int) -> float:
    return round(100 * part / total, 1) if total else 0.0


templates.env.filters.update(money=money, stars=stars, fecha=fecha)
templates.env.globals.update(
    pct=pct,
    ia_configurada=ai_service.is_configured,
    modelo_ia=ai_service.get_model,
    modelo_respaldo_ia=ai_service.get_fallback_model,
    proveedor_ia=ai_service.provider_label,
    admin_protegido=admin_protegido,
)
