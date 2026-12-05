"""Foro público: lo que ve cualquier usuario (temas, mensajes publicados y formulario)."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.forms import MENSAJE_ERRORS, form_errors
from app.services import foro
from app.templating import templates

router = APIRouter(include_in_schema=False)


def _tema_or_404(db: Session, tema_id: int) -> models.Tema:
    tema = foro.obtener_tema(db, tema_id)
    if tema is None:
        raise HTTPException(status_code=404, detail="Tema no encontrado")
    return tema


@router.get("/", response_class=HTMLResponse)
def inicio(request: Request, db: Session = Depends(get_db)):
    temas = [foro.tema_out(t) for t in foro.listar_temas(db)]
    return templates.TemplateResponse(request, "foro/index.html", {"temas": temas})


def _render_tema(request: Request, tema: models.Tema, *, data=None, errors=None, resultado=None, publicado_id=None, status_code=200):
    return templates.TemplateResponse(
        request,
        "foro/tema.html",
        {
            "tema": foro.tema_detalle(tema),
            "data": data or {},
            "errors": errors or {},
            "resultado": resultado,
            "publicado_id": publicado_id,
        },
        status_code=status_code,
    )


@router.get("/temas/{tema_id}", response_class=HTMLResponse)
def ver_tema(request: Request, tema_id: int, db: Session = Depends(get_db), publicado: int | None = None):
    return _render_tema(request, _tema_or_404(db, tema_id), publicado_id=publicado)


@router.post("/temas/{tema_id}/mensajes", response_class=HTMLResponse)
async def enviar_mensaje(
    request: Request,
    tema_id: int,
    db: Session = Depends(get_db),
    autor: str = Form(""),
    texto: str = Form(""),
):
    tema = _tema_or_404(db, tema_id)
    data = {"autor": autor, "texto": texto}
    try:
        payload = schemas.MensajeCreate(autor=autor, texto=texto)
    except ValidationError as exc:
        return _render_tema(request, tema, data=data, errors=form_errors(exc, MENSAJE_ERRORS), status_code=422)

    # El mensaje pasa por la IA ANTES de publicarse.
    mensaje = await foro.publicar_mensaje(db, tema, payload)

    if mensaje.estado == models.PUBLICADO:
        return RedirectResponse(url=f"/temas/{tema.id}?publicado={mensaje.id}#m-{mensaje.id}", status_code=303)

    # Bloqueado o en revisión: no se publica y se explica el motivo al autor.
    db.refresh(tema)
    resultado = foro.mensaje_out(mensaje)
    # Si se bloqueó, se deja el texto en el formulario para que el autor pueda corregirlo.
    data = data if mensaje.estado == models.BLOQUEADO else {"autor": autor}
    return _render_tema(request, tema, data=data, resultado=resultado)
