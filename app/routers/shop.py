"""Tienda: lo que ve el cliente (catálogo, ficha de producto y opiniones)."""

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.forms import COMMENT_ERRORS, form_errors
from app.services import catalog
from app.templating import templates

router = APIRouter(include_in_schema=False)


def _get_product_or_404(db: Session, product_id: int) -> models.Product:
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return product


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    products = [catalog.product_out(p) for p in catalog.list_products(db)]
    return templates.TemplateResponse(request, "shop/index.html", {"products": products})


def _render_product(request: Request, product: models.Product, *, data=None, errors=None, thanks=False, status_code=200):
    return templates.TemplateResponse(
        request,
        "shop/product.html",
        {
            "product": catalog.product_detail(product),
            "data": data or {},
            "errors": errors or {},
            "thanks": thanks,
        },
        status_code=status_code,
    )


@router.get("/productos/{product_id}", response_class=HTMLResponse)
def product_page(request: Request, product_id: int, db: Session = Depends(get_db), gracias: int | None = None):
    product = _get_product_or_404(db, product_id)
    return _render_product(request, product, thanks=bool(gracias))


@router.post("/productos/{product_id}/comentarios", response_class=HTMLResponse)
def create_comment(
    request: Request,
    product_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    customer_name: str = Form(""),
    comment: str = Form(""),
    rating: str = Form(""),
):
    product = _get_product_or_404(db, product_id)
    data = {"customer_name": customer_name, "comment": comment, "rating": rating}
    try:
        payload = schemas.CommentCreate(customer_name=customer_name, comment=comment, rating=rating.strip() or None)
    except ValidationError as exc:
        return _render_product(request, product, data=data, errors=form_errors(exc, COMMENT_ERRORS), status_code=422)

    # Se guarda al instante y la IA lo analiza en segundo plano, después de responder:
    # el cliente no espera a Gemini (además, el análisis solo lo ve el administrador).
    comment = catalog.save_comment(db, product, payload)
    catalog.EN_ANALISIS.add(comment.id)
    background_tasks.add_task(catalog.analyze_in_background, comment.id)
    return RedirectResponse(url=f"/productos/{product.id}?gracias=1#opiniones", status_code=303)
