"""Panel de administración: gestión de productos y análisis de opiniones con IA."""

import asyncio
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import SessionLocal, get_db
from app.forms import PRODUCT_ERRORS, form_errors
from app.security import require_admin
from app import ai_service
from app.services import catalog
from app.templating import templates

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=[Depends(require_admin)])

NOTICES = {
    "producto-creado": ("success", "Producto publicado. Ya aparece en la tienda."),
    "producto-eliminado": ("success", "Producto eliminado junto con sus opiniones."),
    "comentario-eliminado": ("success", "Opinión eliminada."),
    "analizando": ("info", "Analizando las opiniones pendientes en segundo plano. Los resultados aparecerán solos en esta página."),
    "ya-analizando": ("info", "Ya hay un análisis en curso. Los resultados aparecerán solos en esta página."),
    "sin-pendientes": ("success", "No hay opiniones pendientes de análisis."),
    "ia-no-configurada": ("warning", "La IA no está configurada: revisa las variables del archivo .env."),
}

# Pausa entre llamadas para no superar el límite de peticiones por minuto.
PAUSA_IA_SEGUNDOS = 1.0
_reanalysis_lock = asyncio.Lock()


def reanalysis_running() -> bool:
    return _reanalysis_lock.locked()


async def _reanalyze_pending_job() -> None:
    if _reanalysis_lock.locked():
        return
    async with _reanalysis_lock:
        try:
            with SessionLocal() as db:
                for comment in catalog.pending_comments(db):
                    if comment.id in catalog.EN_ANALISIS:
                        continue  # ya lo está analizando la tarea de la tienda
                    await catalog.reanalyze_comment(db, comment)
                    await asyncio.sleep(PAUSA_IA_SEGUNDOS)
        except Exception:  # noqa: BLE001
            logger.exception("Error reanalizando comentarios pendientes")


def _notice(aviso: str | None):
    return NOTICES.get(aviso or "")


def _get_product_or_404(db: Session, product_id: int) -> models.Product:
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return product


def _version(db: Session, product_id: int | None = None) -> str:
    return f"{catalog.data_version(db, product_id)}:{int(reanalysis_running())}"


# --------------------------------------------------------------------------- #
# Actualización automática
# --------------------------------------------------------------------------- #
@router.get("/estado")
def estado(db: Session = Depends(get_db), producto: int | None = None):
    """Versión actual de los datos; las páginas del panel la consultan y se recargan solas si cambia."""
    return JSONResponse({"version": _version(db, producto)}, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db), aviso: str | None = None):
    products = catalog.list_products(db)
    return templates.TemplateResponse(
        request,
        "admin/dashboard.html",
        {
            "products": [catalog.product_out(p) for p in products],
            "overview": catalog.store_overview(products),
            "notice": _notice(aviso),
            "analizando": reanalysis_running(),
            "estado_url": "/admin/estado",
            "version": _version(db),
        },
    )


@router.post("/reanalizar-pendientes")
def reanalyze_pending(background_tasks: BackgroundTasks, db: Session = Depends(get_db), volver: str = Form("/admin")):
    destino = volver if volver.startswith("/admin") else "/admin"
    sep = "&" if "?" in destino else "?"
    if not ai_service.is_configured():
        aviso = "ia-no-configurada"
    elif reanalysis_running():
        aviso = "ya-analizando"
    elif not catalog.pending_comments(db):
        aviso = "sin-pendientes"
    else:
        background_tasks.add_task(_reanalyze_pending_job)
        aviso = "analizando"
    return RedirectResponse(url=f"{destino}{sep}aviso={aviso}", status_code=303)


# --------------------------------------------------------------------------- #
# Productos
# --------------------------------------------------------------------------- #
@router.get("/productos/nuevo", response_class=HTMLResponse)
def new_product_form(request: Request):
    return templates.TemplateResponse(request, "admin/product_form.html", {"data": {}, "errors": {}})


@router.post("/productos/nuevo", response_class=HTMLResponse)
def create_product(
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(""),
    description: str = Form(""),
    price: str = Form(""),
    image_url: str = Form(""),
):
    data = {"name": name, "description": description, "price": price, "image_url": image_url}
    try:
        payload = schemas.ProductCreate(
            name=name,
            description=description,
            price=price.strip().replace(",", ".") or None,
            image_url=image_url,
        )
    except ValidationError as exc:
        return templates.TemplateResponse(
            request,
            "admin/product_form.html",
            {"data": data, "errors": form_errors(exc, PRODUCT_ERRORS)},
            status_code=422,
        )
    product = catalog.create_product(db, payload)
    return RedirectResponse(url=f"/admin/productos/{product.id}?aviso=producto-creado", status_code=303)


@router.get("/productos/{product_id}", response_class=HTMLResponse)
def product_analysis(
    request: Request,
    product_id: int,
    db: Session = Depends(get_db),
    aviso: str | None = None,
    reanalizado: int | None = None,
):
    product = _get_product_or_404(db, product_id)
    notice = _notice(aviso)
    if reanalizado:
        comment = next((c for c in product.comments if c.id == reanalizado), None)
        if comment is not None:
            if comment.sentiment == models.SENTIMIENTO_PENDIENTE:
                notice = ("warning", f"El análisis sigue pendiente: {comment.analysis_error}")
            else:
                notice = ("success", f"Opinión de {comment.customer_name} analizada: {comment.sentiment}.")
    return templates.TemplateResponse(
        request,
        "admin/product.html",
        {
            "product": catalog.product_detail(product),
            "notice": notice,
            "analizando": reanalysis_running(),
            "en_analisis": catalog.EN_ANALISIS,
            "estado_url": f"/admin/estado?producto={product.id}",
            "version": _version(db, product.id),
        },
    )


@router.post("/productos/{product_id}/eliminar")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    catalog.delete_product(db, _get_product_or_404(db, product_id))
    return RedirectResponse(url="/admin?aviso=producto-eliminado", status_code=303)


# --------------------------------------------------------------------------- #
# Comentarios
# --------------------------------------------------------------------------- #
@router.post("/comentarios/{comment_id}/reanalizar")
async def reanalyze_comment(comment_id: int, db: Session = Depends(get_db)):
    comment = catalog.get_comment(db, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comentario no encontrado")
    await catalog.reanalyze_comment(db, comment)
    return RedirectResponse(
        url=f"/admin/productos/{comment.product_id}?reanalizado={comment.id}#c-{comment.id}", status_code=303
    )


@router.post("/comentarios/{comment_id}/eliminar")
def delete_comment(comment_id: int, db: Session = Depends(get_db)):
    comment = catalog.get_comment(db, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comentario no encontrado")
    product_id = comment.product_id
    catalog.delete_comment(db, comment)
    return RedirectResponse(url=f"/admin/productos/{product_id}?aviso=comentario-eliminado#opiniones", status_code=303)
