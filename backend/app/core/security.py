"""Validación del token de sesión de Foundathyon Accounts y rol del usuario autenticado.

El access token es un JWT RS256. Se verifica con la clave pública de la app (JWKS) y se comprueban:
`alg` RS256, cabecera `typ` = `at+jwt`, `iss`, `aud` (el App ID) y `exp`. El `sub` es el UUID del usuario.
El rol NO sale del token: se lee de `public.profiles.role`. La primera vez que se valida la sesión de un usuario
se crea su perfil (`INSERT ... ON CONFLICT (id) DO NOTHING`).
"""
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException
from jwt import PyJWKClient

from app.core.config import settings
from app.core.db import get_pool
from app.services.profile_repository import PostgresProfileStore, ProfileStore

ACCESS_TOKEN_TYP = "at+jwt"


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    role: str


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    # PyJWKClient guarda las claves en memoria y las vuelve a pedir si llega un `kid` desconocido.
    # Foundathyon rechaza (403) el User-Agent por defecto de urllib, así que se envía uno propio.
    return PyJWKClient(
        settings.jwks_url,
        cache_keys=True,
        lifespan=300,
        timeout=10,
        headers={"User-Agent": "synapz-backend/1.0", "Accept": "application/json"},
    )


def _signing_key(token: str) -> Any:
    """Clave pública que firmó el token. Los tests la reemplazan."""
    return _jwks_client().get_signing_key_from_jwt(token).key


def _decode(token: str) -> dict[str, Any]:
    if not settings.FOUNDATHYON_AUTH_URL or not settings.FOUNDATHYON_APP_ID:
        raise _error(500, "INTERNAL", "El servidor no tiene configurado FOUNDATHYON_AUTH_URL o FOUNDATHYON_APP_ID.")
    try:
        header = jwt.get_unverified_header(token)
        if header.get("typ") != ACCESS_TOKEN_TYP:
            raise _error(401, "UNAUTHORIZED", "El token no es un access token.")
        return jwt.decode(
            token,
            _signing_key(token),
            algorithms=["RS256"],
            audience=settings.FOUNDATHYON_APP_ID,
            issuer=settings.FOUNDATHYON_ISSUER,
            leeway=30,
            options={"require": ["sub", "exp", "aud", "iss"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise _error(503, "INTERNAL", "No se pudo consultar a Foundathyon para validar la sesión.") from exc
    except jwt.PyJWTError as exc:
        raise _error(401, "UNAUTHORIZED", "Sesión inválida o expirada.") from exc


def get_profile_store() -> ProfileStore:
    return PostgresProfileStore(get_pool())


def get_current_user(
    store: Annotated[ProfileStore, Depends(get_profile_store)],
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    """Lee `Authorization: Bearer <token>`, crea el perfil si es el primer acceso y devuelve el rol de la base."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _error(401, "UNAUTHORIZED", "Falta el encabezado Authorization.")
    claims = _decode(token)
    try:
        user_id = UUID(str(claims.get("sub")))
    except ValueError as exc:
        raise _error(401, "UNAUTHORIZED", "El token no identifica a un usuario.") from exc
    return CurrentUser(id=user_id, role=store.ensure_profile(user_id, ""))


def get_current_student(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if user.role != "student":
        raise _error(403, "FORBIDDEN", "Este recurso es solo para alumnos.")
    return user


def get_current_teacher(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if user.role != "teacher":
        raise _error(403, "FORBIDDEN", "Este recurso es solo para profesores.")
    return user
