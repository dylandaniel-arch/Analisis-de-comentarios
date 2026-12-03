"""API REST de productos."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import schemas
from app.database import get_db
from app.security import require_admin
from app.services import catalog

router = APIRouter(prefix="/api/products", tags=["productos"])


@router.post(
    "",
    response_model=schemas.ProductOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
    summary="Crear producto (requiere credenciales de administrador)",
)
def create_product(data: schemas.ProductCreate, db: Session = Depends(get_db)):
    product = catalog.create_product(db, data)
    return catalog.product_out(product)


@router.get("", response_model=list[schemas.ProductOut])
def list_products(db: Session = Depends(get_db)):
    return [catalog.product_out(p) for p in catalog.list_products(db)]


@router.get("/{product_id}", response_model=schemas.ProductDetail)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = catalog.get_product(db, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return catalog.product_detail(product)
