"""Utilidades para los formularios HTML."""

from pydantic import ValidationError

TEMA_ERRORS = {
    "titulo": "El título es obligatorio (entre 3 y 150 caracteres).",
    "seccion": "La sección es obligatoria (máximo 40 caracteres).",
    "descripcion": "La descripción es obligatoria (máximo 2000 caracteres).",
}
MENSAJE_ERRORS = {
    "autor": "Tu nombre es obligatorio (máximo 60 caracteres).",
    "texto": "El mensaje es obligatorio (máximo 2000 caracteres).",
}


def form_errors(exc: ValidationError, messages: dict[str, str]) -> dict[str, str]:
    errors = {}
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else ""
        errors.setdefault(field, messages.get(field, err["msg"]))
    return errors
