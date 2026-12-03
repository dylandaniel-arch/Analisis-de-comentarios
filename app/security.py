"""Acceso al panel de administración con HTTP Basic.

Las credenciales se leen de las variables de entorno ADMIN_USER (por defecto
"admin") y ADMIN_PASSWORD. Si ADMIN_PASSWORD no está definida, el panel queda
abierto (útil en desarrollo) y se muestra un aviso.
"""

import os
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

_basic = HTTPBasic(auto_error=False, realm="Panel de administracion")


def admin_user() -> str:
    return (os.getenv("ADMIN_USER") or "admin").strip()


def admin_password() -> str:
    return (os.getenv("ADMIN_PASSWORD") or "").strip()


def admin_protegido() -> bool:
    return bool(admin_password())


def require_admin(credentials: HTTPBasicCredentials | None = Depends(_basic)) -> None:
    password = admin_password()
    if not password:
        return
    valid = credentials is not None and (
        secrets.compare_digest(credentials.username.encode(), admin_user().encode())
        & secrets.compare_digest(credentials.password.encode(), password.encode())
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales de administrador incorrectas",
            headers={"WWW-Authenticate": 'Basic realm="Panel de administracion", charset="UTF-8"'},
        )
