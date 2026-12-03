"""Esquemas Pydantic de entrada/salida."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

Sentimiento = Literal["positivo", "negativo", "neutro"]
EstadoSentimiento = Literal["positivo", "negativo", "neutro", "pendiente"]

MAX_PUNTOS = 10
MAX_LARGO_PUNTO = 200


# --------------------------------------------------------------------------- #
# Análisis con IA (esquema que debe devolver el modelo)
# --------------------------------------------------------------------------- #
class AnalysisResult(BaseModel):
    sentimiento: Sentimiento
    puntos_fuertes: list[str] = Field(default_factory=list)
    fallos: list[str] = Field(default_factory=list)
    confianza: float = Field(ge=0, le=1)

    @field_validator("sentimiento", mode="before")
    @classmethod
    def _normalizar_sentimiento(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            return {
                "positive": "positivo",
                "negative": "negativo",
                "neutral": "neutro",
                "mixto": "neutro",
                "mixed": "neutro",
            }.get(v, v)
        return v

    @field_validator("puntos_fuertes", "fallos", mode="before")
    @classmethod
    def _limpiar_lista(cls, v):
        if v is None:
            return []
        if not isinstance(v, list):
            return v  # que falle la validación
        limpios, vistos = [], set()
        for item in v:
            if not isinstance(item, str):
                continue
            texto = " ".join(item.split())[:MAX_LARGO_PUNTO]
            clave = texto.casefold()
            if texto and clave not in vistos:
                vistos.add(clave)
                limpios.append(texto)
        return limpios[:MAX_PUNTOS]

    @field_validator("confianza", mode="before")
    @classmethod
    def _normalizar_confianza(cls, v):
        # Algunos modelos devuelven porcentajes (p. ej. 85) en lugar de 0.85
        if isinstance(v, (int, float)) and 1 < v <= 100:
            return v / 100
        return v


class AnalyzeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000, examples=["La batería dura muchísimo, pero la pantalla se raya fácil."])
    model_config = ConfigDict(str_strip_whitespace=True)


class AnalyzeResponse(BaseModel):
    ok: bool
    analysis: AnalysisResult | None = None
    error: str | None = None
    model: str


# --------------------------------------------------------------------------- #
# Productos
# --------------------------------------------------------------------------- #
class ProductCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120, examples=["Auriculares inalámbricos"])
    description: str = Field(min_length=1, max_length=5000, examples=["Bluetooth 5.3, 30 h de batería."])
    price: float = Field(ge=0, le=100_000_000, allow_inf_nan=False, examples=[49.99])
    image_url: HttpUrl | None = Field(default=None, examples=["https://picsum.photos/seed/audio/600/450"])

    @field_validator("image_url", mode="before")
    @classmethod
    def _vacio_a_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("price")
    @classmethod
    def _redondear(cls, v: float) -> float:
        return round(v, 2)


class SentimentCounts(BaseModel):
    positivo: int = 0
    negativo: int = 0
    neutro: int = 0
    pendiente: int = 0


class TopItem(BaseModel):
    text: str
    mentions: int


class ProductSummary(BaseModel):
    total_comments: int
    sentiment_counts: SentimentCounts
    average_rating: float | None
    top_strengths: list[TopItem]
    top_weaknesses: list[TopItem]


class ProductOut(BaseModel):
    id: int
    name: str
    description: str
    price: float
    image_url: str | None
    created_at: datetime
    comment_count: int
    average_rating: float | None
    sentiment_counts: SentimentCounts


# --------------------------------------------------------------------------- #
# Comentarios
# --------------------------------------------------------------------------- #
class CommentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    customer_name: str = Field(min_length=1, max_length=80, examples=["Ana"])
    comment: str = Field(min_length=1, max_length=2000, examples=["Suenan genial, pero el estuche se abre solo."])
    rating: int | None = Field(default=None, ge=1, le=5, examples=[4])


class CommentAnalysis(BaseModel):
    sentimiento: EstadoSentimiento
    puntos_fuertes: list[str]
    fallos: list[str]
    confianza: float | None
    model: str | None
    error: str | None
    analyzed_at: datetime | None


class CommentOut(BaseModel):
    id: int
    product_id: int
    customer_name: str
    comment: str
    rating: int | None
    created_at: datetime
    analysis: CommentAnalysis


class ProductDetail(ProductOut):
    summary: ProductSummary
    comments: list[CommentOut]
