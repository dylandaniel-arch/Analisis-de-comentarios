"""API REST de comentarios."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import schemas
from app.database import get_db
from app.security import require_admin
from app.services import catalog

router = APIRouter(tags=["comentarios"])


@router.post(
    "/api/products/{product_id}/comments",
    response_model=schemas.CommentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear comentario (se analiza con IA al guardarse)",
)
async def create_comment(product_id: int, data: schemas.CommentCreate, db: Session = Depends(get_db)):
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    comment = await catalog.add_comment(db, product, data)
    return catalog.comment_out(comment)


@router.get("/api/products/{product_id}/comments", response_model=list[schemas.CommentOut])
def list_comments(product_id: int, db: Session = Depends(get_db)):
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return [catalog.comment_out(c) for c in product.comments]


@router.post(
    "/api/comments/{comment_id}/reanalyze",
    response_model=schemas.CommentOut,
    dependencies=[Depends(require_admin)],
    summary="Volver a analizar un comentario (requiere credenciales de administrador)",
)
async def reanalyze_comment(comment_id: int, db: Session = Depends(get_db)):
    comment = catalog.get_comment(db, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comentario no encontrado")
    return catalog.comment_out(await catalog.reanalyze_comment(db, comment))
