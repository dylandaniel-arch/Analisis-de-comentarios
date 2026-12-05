"""Esquemas Pydantic: reglas de validación de los datos de entrada y salida."""

import unicodedata
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Decision = Literal["aprobado", "bloqueado"]
Categoria = Literal["lenguaje_ofensivo", "spam", "publicidad"]
Estado = Literal["publicado", "bloqueado", "en_revision"]

MAX_MOTIVO = 400
MOTIVO_APROBADO = "El mensaje es respetuoso y no contiene spam ni publicidad."

_DECISIONES = {
    "aprobado": "aprobado", "aprobada": "aprobado", "aprobar": "aprobado", "aceptado": "aprobado",
    "permitido": "aprobado", "publicar": "aprobado", "publicado": "aprobado",
    "approved": "aprobado", "approve": "aprobado", "allow": "aprobado", "allowed": "aprobado",
    "bloqueado": "bloqueado", "bloqueada": "bloqueado", "bloquear": "bloqueado", "rechazado": "bloqueado",
    "rechazar": "bloqueado", "blocked": "bloqueado", "block": "bloqueado", "reject": "bloqueado", "rejected": "bloqueado",
}
_CATEGORIAS = {
    "lenguaje_ofensivo": "lenguaje_ofensivo", "ofensivo": "lenguaje_ofensivo", "insulto": "lenguaje_ofensivo",
    "insultos": "lenguaje_ofensivo", "acoso": "lenguaje_ofensivo", "odio": "lenguaje_ofensivo",
    "discurso_de_odio": "lenguaje_ofensivo", "discriminacion": "lenguaje_ofensivo", "amenaza": "lenguaje_ofensivo",
    "amenazas": "lenguaje_ofensivo", "toxico": "lenguaje_ofensivo", "toxicidad": "lenguaje_ofensivo",
    "offensive": "lenguaje_ofensivo", "offensive_language": "lenguaje_ofensivo", "hate": "lenguaje_ofensivo",
    "harassment": "lenguaje_ofensivo", "insult": "lenguaje_ofensivo",
    "spam": "spam", "phishing": "spam", "estafa": "spam", "fraude": "spam", "scam": "spam",
    "publicidad": "publicidad", "publicidad_no_deseada": "publicidad", "anuncio": "publicidad",
    "promocion": "publicidad", "comercial": "publicidad", "venta": "publicidad",
    "advertising": "publicidad", "ads": "publicidad", "promotion": "publicidad",
}


def _clave(texto: str) -> str:
    """minúsculas, sin tildes y con guiones bajos: 'Lenguaje Ofensivo' -> 'lenguaje_ofensivo'."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c))
    return "_".join(sin_tildes.replace("-", " ").split())


# --------------------------------------------------------------------------- #
# Respuesta de la IA (esquema JSON que debe devolver el modelo)
# --------------------------------------------------------------------------- #
class ModeracionIA(BaseModel):
    """Decisión del moderador automático. Si el JSON de la IA no cumple esto, se rechaza."""

    decision: Decision
    categorias: list[Categoria] = Field(default_factory=list)
    motivo: str = ""
    confianza: float = Field(ge=0, le=1)

    @field_validator("decision", mode="before")
    @classmethod
    def _normalizar_decision(cls, v):
        return _DECISIONES.get(_clave(v), v) if isinstance(v, str) else v

    @field_validator("categorias", mode="before")
    @classmethod
    def _normalizar_categorias(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            return v  # que falle la validación
        limpias: list[str] = []
        for item in v:
            cat = _CATEGORIAS.get(_clave(item)) if isinstance(item, str) else None
            if cat and cat not in limpias:
                limpias.append(cat)
        return limpias

    @field_validator("motivo", mode="before")
    @classmethod
    def _limpiar_motivo(cls, v):
        if v is None:
            return ""
        return " ".join(v.split())[:MAX_MOTIVO] if isinstance(v, str) else v

    @field_validator("confianza", mode="before")
    @classmethod
    def _normalizar_confianza(cls, v):
        # Algunos modelos devuelven porcentajes (p. ej. 85) en lugar de 0.85
        if isinstance(v, (int, float)) and 1 < v <= 100:
            return v / 100
        return v

    @model_validator(mode="after")
    def _coherencia(self):
        if self.decision == "aprobado":
            self.categorias = []
            self.motivo = self.motivo or MOTIVO_APROBADO
        else:
            if not self.categorias:
                raise ValueError("Un mensaje bloqueado debe indicar al menos una categoría válida.")
            if not self.motivo:
                raise ValueError("Un mensaje bloqueado debe explicar el motivo.")
        return self


class ModerarRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    texto: str = Field(min_length=1, max_length=2000, examples=["Compra seguidores baratos en mi web, escríbeme al WhatsApp!!!"])
    tema: str | None = Field(default=None, max_length=150, description="Título del hilo, para dar contexto (opcional)")


class ModerarResponse(BaseModel):
    ok: bool
    moderacion: ModeracionIA | None = None
    error: str | None = None
    modelo: str


# --------------------------------------------------------------------------- #
# Temas (hilos del foro)
# --------------------------------------------------------------------------- #
class TemaCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    titulo: str = Field(min_length=3, max_length=150, examples=["¿Qué laptop me recomiendan para programar?"])
    seccion: str = Field(min_length=1, max_length=40, examples=["Hardware"])
    descripcion: str = Field(min_length=1, max_length=2000, examples=["Busco algo para estudiar programación."])


class ConteoEstados(BaseModel):
    publicado: int = 0
    bloqueado: int = 0
    en_revision: int = 0


class ConteoCategorias(BaseModel):
    lenguaje_ofensivo: int = 0
    spam: int = 0
    publicidad: int = 0


class TemaOut(BaseModel):
    id: int
    titulo: str
    seccion: str
    descripcion: str
    created_at: datetime
    mensajes_publicados: int
    ultimo_mensaje_at: datetime | None


# --------------------------------------------------------------------------- #
# Mensajes
# --------------------------------------------------------------------------- #
class MensajeCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    autor: str = Field(min_length=1, max_length=60, examples=["Ana"])
    texto: str = Field(min_length=1, max_length=2000, examples=["Yo uso una con 16 GB de RAM y me va perfecto."])


class MensajePublico(BaseModel):
    """Lo que cualquiera ve en el foro (solo mensajes publicados)."""

    id: int
    autor: str
    texto: str
    created_at: datetime


class Moderacion(BaseModel):
    estado: Estado
    categorias: list[str]
    motivo: str | None
    confianza: float | None
    modelo: str | None
    error: str | None
    moderado_at: datetime | None
    decision_manual: str | None


class MensajeOut(BaseModel):
    """Mensaje con el resultado de su moderación (para el autor y el moderador)."""

    id: int
    tema_id: int
    autor: str
    texto: str
    created_at: datetime
    moderacion: Moderacion


class TemaDetalle(TemaOut):
    mensajes: list[MensajePublico]


class ResumenModeracion(BaseModel):
    total_mensajes: int
    estados: ConteoEstados
    categorias: ConteoCategorias
    porcentaje_bloqueados: float


class BloquearRequest(BaseModel):
    categoria: Categoria = Field(default="spam", description="Motivo del bloqueo manual")
