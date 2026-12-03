"""Páginas HTML (Jinja2)."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.services import catalog
from app.templating import templates

router = APIRouter(include_in_schema=False)

PRODUCT_ERRORS = {
    "name": "El nombre es obligatorio (máximo 120 caracteres).",
    "description": "La descripción es obligatoria (máximo 5000 caracteres).",
    "price": "Introduce un precio válido mayor o igual a 0.",
    "image_url": "La URL de la imagen debe empezar por http:// o https://.",
}
COMMENT_ERRORS = {
    "customer_name": "Tu nombre es obligatorio (máximo 80 caracteres).",
    "comment": "El comentario es obligatorio (máximo 2000 caracteres).",
    "rating": "La calificación debe estar entre 1 y 5.",
}


def _form_errors(exc: ValidationError, messages: dict[str, str]) -> dict[str, str]:
    errors = {}
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else ""
        errors.setdefault(field, messages.get(field, err["msg"]))
    return errors


def _get_product_or_404(db: Session, product_id: int) -> models.Product:
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return product


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    products = [catalog.product_out(p) for p in catalog.list_products(db)]
    return templates.TemplateResponse(request, "index.html", {"products": products})


@router.get("/productos/nuevo", response_class=HTMLResponse)
def new_product_form(request: Request):
    return templates.TemplateResponse(request, "product_form.html", {"data": {}, "errors": {}})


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
            "product_form.html",
            {"data": data, "errors": _form_errors(exc, PRODUCT_ERRORS)},
            status_code=422,
        )
    product = catalog.create_product(db, payload)
    return RedirectResponse(url=f"/productos/{product.id}?creado=1", status_code=303)


def _render_detail(request: Request, product: models.Product, *, notice=None, data=None, errors=None, status_code=200):
    return templates.TemplateResponse(
        request,
        "product_detail.html",
        {
            "product": catalog.product_detail(product),
            "notice": notice,
            "data": data or {},
            "errors": errors or {},
        },
        status_code=status_code,
    )


@router.get("/productos/{product_id}", response_class=HTMLResponse)
def product_page(
    request: Request,
    product_id: int,
    db: Session = Depends(get_db),
    creado: int | None = None,
    nuevo: int | None = None,
    reanalizado: int | None = None,
):
    product = _get_product_or_404(db, product_id)
    notice = None
    if creado:
        notice = ("success", "Producto publicado correctamente.")
    comment_id = nuevo or reanalizado
    comment = next((c for c in product.comments if c.id == comment_id), None) if comment_id else None
    if comment is not None:
        prefijo = "Comentario publicado." if nuevo else "Comentario reanalizado."
        if comment.sentiment == models.SENTIMIENTO_PENDIENTE:
            notice = ("warning", f"{prefijo} El análisis con IA quedó pendiente: {comment.analysis_error}")
        else:
            notice = ("success", f"{prefijo} Sentimiento detectado por la IA: {comment.sentiment}.")
    return _render_detail(request, product, notice=notice)


@router.post("/productos/{product_id}/comentarios", response_class=HTMLResponse)
def create_comment(
    request: Request,
    product_id: int,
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
        return _render_detail(request, product, data=data, errors=_form_errors(exc, COMMENT_ERRORS), status_code=422)

    new_comment = catalog.add_comment(db, product, payload)
    return RedirectResponse(
        url=f"/productos/{product.id}?nuevo={new_comment.id}#c-{new_comment.id}", status_code=303
    )


@router.post("/comentarios/{comment_id}/reanalizar")
def reanalyze_comment(comment_id: int, db: Session = Depends(get_db)):
    comment = catalog.get_comment(db, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comentario no encontrado")
    catalog.reanalyze_comment(db, comment)
    return RedirectResponse(
        url=f"/productos/{comment.product_id}?reanalizado={comment.id}#c-{comment.id}", status_code=303
    )
