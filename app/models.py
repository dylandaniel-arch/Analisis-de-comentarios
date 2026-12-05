"""Modelos de base de datos: temas del foro y mensajes con su moderación."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# Estados de un mensaje
PUBLICADO = "publicado"      # pasó la moderación y se ve en el foro
BLOQUEADO = "bloqueado"      # la IA (o un moderador) lo bloqueó; no se publica
EN_REVISION = "en_revision"  # la IA no respondió: queda retenido hasta revisarlo
ESTADOS = (PUBLICADO, BLOQUEADO, EN_REVISION)

# Categorías de bloqueo y su nombre para mostrar
CATEGORIAS = {
    "lenguaje_ofensivo": "Lenguaje ofensivo",
    "spam": "Spam",
    "publicidad": "Publicidad no deseada",
}


class Tema(Base):
    """Un hilo de conversación del foro."""

    __tablename__ = "temas"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(150))
    seccion: Mapped[str] = mapped_column(String(40))
    descripcion: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    mensajes: Mapped[list["Mensaje"]] = relationship(
        back_populates="tema",
        cascade="all, delete-orphan",
        order_by="Mensaje.id",
    )


class Mensaje(Base):
    """Mensaje escrito por un usuario. Solo se ve en el foro si su estado es «publicado»."""

    __tablename__ = "mensajes"

    id: Mapped[int] = mapped_column(primary_key=True)
    tema_id: Mapped[int] = mapped_column(ForeignKey("temas.id", ondelete="CASCADE"), index=True)
    autor: Mapped[str] = mapped_column(String(60))
    texto: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    # Resultado de la moderación
    estado: Mapped[str] = mapped_column(String(15), default=EN_REVISION, index=True)
    categorias: Mapped[list[str]] = mapped_column(JSON, default=list)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    confianza: Mapped[float | None] = mapped_column(Float, nullable=True)
    modelo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    moderado_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Si un moderador humano cambió la decisión de la IA: "publicado" o "bloqueado"
    decision_manual: Mapped[str | None] = mapped_column(String(15), nullable=True)

    tema: Mapped[Tema] = relationship(back_populates="mensajes")
