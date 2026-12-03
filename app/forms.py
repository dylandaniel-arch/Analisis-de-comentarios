"""Utilidades para los formularios HTML."""

from pydantic import ValidationError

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


def form_errors(exc: ValidationError, messages: dict[str, str]) -> dict[str, str]:
    errors = {}
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else ""
        errors.setdefault(field, messages.get(field, err["msg"]))
    return errors
