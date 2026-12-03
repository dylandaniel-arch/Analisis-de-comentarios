"""Lógica de negocio: productos, comentarios y resumen agregado."""

from __future__ import annotations

import logging
import unicodedata
from collections import Counter
from datetime import datetime
from typing import Iterable

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from app import models, schemas
from app.database import SessionLocal
from app.models import SENTIMIENTO_PENDIENTE
from app import ai_service

logger = logging.getLogger(__name__)

TOP_N = 5


# --------------------------------------------------------------------------- #
# Productos
# --------------------------------------------------------------------------- #
def create_product(db: Session, data: schemas.ProductCreate) -> models.Product:
    product = models.Product(
        name=data.name,
        description=data.description,
        price=data.price,
        image_url=str(data.image_url) if data.image_url else None,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def list_products(db: Session) -> list[models.Product]:
    stmt = (
        select(models.Product)
        .options(selectinload(models.Product.comments))
        .order_by(models.Product.id.desc())
    )
    return list(db.scalars(stmt))


def get_product(db: Session, product_id: int) -> models.Product | None:
    stmt = (
        select(models.Product)
        .options(selectinload(models.Product.comments))
        .where(models.Product.id == product_id)
    )
    return db.scalars(stmt).first()


# --------------------------------------------------------------------------- #
# Comentarios
# --------------------------------------------------------------------------- #
def get_comment(db: Session, comment_id: int) -> models.Comment | None:
    return db.get(models.Comment, comment_id)


def save_comment(db: Session, product: models.Product, data: schemas.CommentCreate) -> models.Comment:
    """Guarda el comentario como «pendiente», todavía sin análisis de IA."""
    comment = models.Comment(
        product_id=product.id,
        customer_name=data.customer_name,
        text=data.comment,
        rating=data.rating,
        sentiment=SENTIMIENTO_PENDIENTE,
        strengths=[],
        weaknesses=[],
    )
    db.add(comment)
    db.commit()
    return comment


async def add_comment(db: Session, product: models.Product, data: schemas.CommentCreate) -> models.Comment:
    """Guarda el comentario y espera su análisis con IA (lo usa la API REST, que devuelve el análisis).

    Se guarda primero para que el comentario nunca se pierda aunque el análisis falle.
    """
    comment = save_comment(db, product, data)
    await _apply_analysis(comment, product.name)
    db.commit()
    return comment


# Comentarios que la IA está analizando ahora mismo en segundo plano (ids).
EN_ANALISIS: set[int] = set()


async def analyze_in_background(comment_id: int) -> None:
    """Analiza un comentario ya guardado, después de responder al cliente.

    Usa su propia sesión de base de datos porque la de la petición ya se cerró.
    """
    EN_ANALISIS.add(comment_id)
    try:
        with SessionLocal() as db:
            comment = db.get(models.Comment, comment_id)
            if comment is not None:
                await reanalyze_comment(db, comment)
    except StaleDataError:
        # El administrador borró la opinión mientras la IA la analizaba: no hay nada que guardar.
        logger.info("El comentario %s se eliminó mientras se analizaba", comment_id)
    except Exception:  # noqa: BLE001
        logger.exception("Error analizando el comentario %s en segundo plano", comment_id)
    finally:
        EN_ANALISIS.discard(comment_id)


def pending_comments(db: Session) -> list[models.Comment]:
    stmt = (
        select(models.Comment)
        .where(models.Comment.sentiment == SENTIMIENTO_PENDIENTE)
        .order_by(models.Comment.id)
    )
    return list(db.scalars(stmt))


def delete_product(db: Session, product: models.Product) -> None:
    db.delete(product)
    db.commit()


def delete_comment(db: Session, comment: models.Comment) -> None:
    db.delete(comment)
    db.commit()


async def reanalyze_comment(db: Session, comment: models.Comment) -> models.Comment:
    await _apply_analysis(comment, comment.product.name)
    db.commit()
    return comment


async def _apply_analysis(comment: models.Comment, product_name: str) -> None:
    outcome = await ai_service.procesar_con_ia(comment.text, producto=product_name, calificacion=comment.rating)
    comment.analysis_model = outcome.model
    comment.analyzed_at = datetime.now()
    if outcome.result is not None:
        comment.sentiment = outcome.result.sentimiento
        comment.strengths = outcome.result.puntos_fuertes
        comment.weaknesses = outcome.result.fallos
        comment.confidence = outcome.result.confianza
        comment.analysis_error = None
    elif comment.sentiment == SENTIMIENTO_PENDIENTE:
        # Si ya tenía un análisis válido, un reintento fallido no lo borra.
        comment.analysis_error = outcome.error


# --------------------------------------------------------------------------- #
# Resumen agregado
# --------------------------------------------------------------------------- #
def _key(texto: str) -> str:
    """Clave de agrupación: minúsculas, sin tildes, sin puntuación final."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split()).strip(" .,;:!¡?¿")


def _top(listas: Iterable[list[str]], n: int = TOP_N) -> list[schemas.TopItem]:
    contador: Counter[str] = Counter()
    etiqueta: dict[str, str] = {}
    for items in listas:
        vistos_en_comentario = set()
        for item in items or []:
            clave = _key(item)
            if not clave or clave in vistos_en_comentario:
                continue
            vistos_en_comentario.add(clave)
            etiqueta.setdefault(clave, item)
            contador[clave] += 1
    return [schemas.TopItem(text=etiqueta[k], mentions=v) for k, v in contador.most_common(n)]


def sentiment_counts(comments: list[models.Comment]) -> schemas.SentimentCounts:
    counts = Counter(c.sentiment for c in comments)
    return schemas.SentimentCounts(**{k: counts.get(k, 0) for k in schemas.SentimentCounts.model_fields})


def average_rating(comments: list[models.Comment]) -> float | None:
    ratings = [c.rating for c in comments if c.rating]
    return round(sum(ratings) / len(ratings), 2) if ratings else None


def build_summary(comments: list[models.Comment]) -> schemas.ProductSummary:
    # Orden cronológico: la etiqueta mostrada es la primera redacción de cada punto.
    cronologico = sorted(comments, key=lambda c: c.id)
    return schemas.ProductSummary(
        total_comments=len(comments),
        sentiment_counts=sentiment_counts(comments),
        average_rating=average_rating(comments),
        top_strengths=_top(c.strengths for c in cronologico),
        top_weaknesses=_top(c.weaknesses for c in cronologico),
    )


def data_version(db: Session, product_id: int | None = None) -> str:
    """Huella de los datos: cambia cuando llega, se analiza o se borra una opinión (o un producto).

    El panel la consulta cada pocos segundos para actualizarse solo.
    """
    pendiente = case((models.Comment.sentiment == SENTIMIENTO_PENDIENTE, 1), else_=0)
    stmt = select(
        func.count(models.Comment.id),
        func.max(models.Comment.id),
        func.max(models.Comment.analyzed_at),
        func.sum(pendiente),
    )
    if product_id is not None:
        stmt = stmt.where(models.Comment.product_id == product_id)
    total, ultimo_id, ultimo_analisis, pendientes = db.execute(stmt).one()
    productos = db.scalar(select(func.count(models.Product.id)))
    return f"{productos}:{total}:{ultimo_id}:{ultimo_analisis}:{pendientes or 0}"


def store_overview(products: list[models.Product]) -> dict:
    """Indicadores globales de la tienda para el panel de administración."""
    comments = [c for p in products for c in p.comments]
    summary = build_summary(comments)
    return {
        "total_products": len(products),
        "summary": summary,
    }


# --------------------------------------------------------------------------- #
# Serialización
# --------------------------------------------------------------------------- #
def comment_out(c: models.Comment) -> schemas.CommentOut:
    return schemas.CommentOut(
        id=c.id,
        product_id=c.product_id,
        customer_name=c.customer_name,
        comment=c.text,
        rating=c.rating,
        created_at=c.created_at,
        analysis=schemas.CommentAnalysis(
            sentimiento=c.sentiment,
            puntos_fuertes=c.strengths or [],
            fallos=c.weaknesses or [],
            confianza=c.confidence,
            model=c.analysis_model,
            error=c.analysis_error if c.sentiment == SENTIMIENTO_PENDIENTE else None,
            analyzed_at=c.analyzed_at,
        ),
    )


def product_out(p: models.Product) -> schemas.ProductOut:
    return schemas.ProductOut(
        id=p.id,
        name=p.name,
        description=p.description,
        price=p.price,
        image_url=p.image_url,
        created_at=p.created_at,
        comment_count=len(p.comments),
        average_rating=average_rating(p.comments),
        sentiment_counts=sentiment_counts(p.comments),
    )


def product_detail(p: models.Product) -> schemas.ProductDetail:
    return schemas.ProductDetail(
        **product_out(p).model_dump(),
        summary=build_summary(p.comments),
        comments=[comment_out(c) for c in p.comments],
    )
