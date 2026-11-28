"""Validación de la sesión de Foundathyon Auth y alta automática del perfil.

Flujo de `get_current_user`:
1. Lee `Authorization: Bearer <token>`.
2. Valida el access token que emite el componente `<accounts-sign-in>` con Foundathyon Accounts:
   `GET {FOUNDATHYON_AUTH_URL}/jwt/info`, igual que el SDK embebido (llave publicable + token en `X-Accounts-Authorization`).
3. Sincroniza el perfil en `public.profiles` (INSERT ... ON CONFLICT (id) DO UPDATE) y devuelve el perfil.

El rol sale de `public.profiles.role`, nunca del token ni del cliente.
"""
import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Annotated, Any, Callable, TypedDict
from uuid import UUID

import httpx
import psycopg
import psycopg_pool
from fastapi import Depends, Header, HTTPException

from app.core.config import settings
from app.core.db import get_pool
from app.services.profile_repository import PostgresProfileStore, ProfileStore

# Endpoint de Foundathyon Accounts que valida un access token y devuelve sus datos.
JWT_INFO_PATH = "/jwt/info"
# Encabezados que usa el SDK `accounts.js` en sus llamadas a Accounts.
PUBLISHABLE_KEY_HEADER = "X-Accounts-Publishable-Key"
CLIENT_HEADER = "X-Accounts-Client"
CLIENT_VALUE = "embedded/1"
AUTHORIZATION_HEADER = "X-Accounts-Authorization"
_TIMEOUT_SECONDS = 10.0
_CACHE_TTL_SECONDS = 30.0
_CACHE_MAX = 1024


class CurrentUser(TypedDict):
    id: UUID
    role: str
    full_name: str
    interests: dict[str, Any]
    onboarding_completed: bool


@dataclass(frozen=True)
class FoundathyonUser:
    id: UUID
    full_name: str


IdentityVerifier = Callable[[str], FoundathyonUser]

# Se usa el logger de uvicorn para que los mensajes salgan en la consola del servidor.
logger = logging.getLogger("uvicorn.error")


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _first_str(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def parse_foundathyon_user(body: Any) -> FoundathyonUser:
    """Extrae el UUID y el nombre de la respuesta de Accounts, que puede venir envuelta en `data` o `user`."""
    node = body
    for wrapper in ("data", "user", "claims"):
        if isinstance(node, dict) and isinstance(node.get(wrapper), dict):
            node = node[wrapper]
    if not isinstance(node, dict):
        logger.error("Foundathyon devolvió un cuerpo que no es un objeto JSON: %r", body)
        raise _error(503, "INTERNAL", "Foundathyon respondió algo inesperado al validar la sesión.")
    try:
        user_id = UUID(_first_str(node, ("user_id", "id", "uuid", "sub")))
    except ValueError as exc:
        logger.error("Foundathyon no devolvió un UUID en %s. Claves recibidas: %s", ("user_id", "id", "sub"), sorted(node))
        raise _error(503, "INTERNAL", "Foundathyon no devolvió un identificador de usuario válido.") from exc
    full_name = _first_str(node, ("full_name", "name", "display_name"))
    if not full_name:
        full_name = " ".join(p for p in (_first_str(node, ("first_name",)), _first_str(node, ("last_name",))) if p)
    if not full_name:
        full_name = _first_str(node, ("email",)).split("@")[0]
    return FoundathyonUser(id=user_id, full_name=full_name)


_cache: dict[str, tuple[float, FoundathyonUser]] = {}


def fetch_foundathyon_user(token: str) -> FoundathyonUser:
    """Valida el token con Foundathyon Accounts. Guarda el resultado 30 s para no repetir la llamada."""
    if not settings.FOUNDATHYON_PUBLISHABLE_KEY:
        raise _error(500, "INTERNAL", "El servidor no tiene configurado FOUNDATHYON_PUBLISHABLE_KEY.")

    key = hashlib.sha256(token.encode()).hexdigest()
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]

    try:
        response = httpx.get(
            f"{settings.FOUNDATHYON_AUTH_URL}{JWT_INFO_PATH}",
            headers={
                PUBLISHABLE_KEY_HEADER: settings.FOUNDATHYON_PUBLISHABLE_KEY,
                CLIENT_HEADER: CLIENT_VALUE,
                AUTHORIZATION_HEADER: f"Bearer {token}",
            },
            timeout=_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        logger.error("No se pudo contactar a Foundathyon (%s): %s", JWT_INFO_PATH, exc)
        raise _error(503, "INTERNAL", "No se pudo validar la sesión con Foundathyon.") from exc

    if response.status_code >= 400:
        logger.warning("Foundathyon rechazó el token: HTTP %s en %s. Respuesta: %.300s", response.status_code, JWT_INFO_PATH, response.text)
    if response.status_code in (401, 403):
        raise _error(401, "UNAUTHORIZED", "Sesión inválida o expirada.")
    if response.status_code >= 400:
        raise _error(503, "INTERNAL", "No se pudo validar la sesión con Foundathyon.")
    try:
        user = parse_foundathyon_user(response.json())
    except ValueError as exc:
        raise _error(503, "INTERNAL", "Foundathyon respondió algo inesperado al validar la sesión.") from exc

    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[key] = (time.monotonic() + _CACHE_TTL_SECONDS, user)
    return user


def get_identity_verifier() -> IdentityVerifier:
    return fetch_foundathyon_user


def get_profile_store() -> ProfileStore:
    return PostgresProfileStore(get_pool())


def get_current_user(
    verify: Annotated[IdentityVerifier, Depends(get_identity_verifier)],
    store: Annotated[ProfileStore, Depends(get_profile_store)],
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _error(401, "UNAUTHORIZED", "Falta el encabezado Authorization.")
    identity = verify(token.strip())
    try:
        profile = store.sync_profile(identity.id, identity.full_name)
    except (psycopg.Error, psycopg_pool.PoolTimeout, RuntimeError) as exc:
        logger.exception("Falló el INSERT/UPSERT en public.profiles para el usuario %s: %s", identity.id, exc)
        raise _error(503, "INTERNAL", "No se pudo acceder a la base de datos de perfiles.") from exc
    return CurrentUser(
        id=UUID(str(profile["id"])),
        role=str(profile["role"]),
        full_name=str(profile["full_name"]),
        interests=dict(profile["interests"] or {}),
        onboarding_completed=bool(profile["onboarding_completed"]),
    )


def get_current_student(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if user["role"] != "student":
        raise _error(403, "FORBIDDEN", "Este recurso es solo para alumnos.")
    return user


def get_current_teacher(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if user["role"] != "teacher":
        raise _error(403, "FORBIDDEN", "Este recurso es solo para docentes.")
    return user
