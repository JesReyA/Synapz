"""Perfiles de usuario en `public.profiles`. Único módulo que crea y sincroniza perfiles."""
from typing import Any, Protocol
from uuid import UUID

from psycopg_pool import ConnectionPool

# Foundathyon PostgreSQL no tiene esquema `auth` ni triggers: el perfil se crea al validar la sesión.
# El rol no se envía: nace `student` por el valor por defecto de la tabla y solo un administrador lo cambia.
UPSERT_PROFILE = (
    "INSERT INTO public.profiles (id, full_name) VALUES (%s, %s) "
    "ON CONFLICT (id) DO UPDATE SET full_name = COALESCE(NULLIF(EXCLUDED.full_name, ''), profiles.full_name) "
    "RETURNING id, role, full_name, interests, onboarding_completed"
)


class ProfileStore(Protocol):
    def sync_profile(self, user_id: UUID, full_name: str) -> dict[str, Any]:
        """Crea el perfil si no existe, actualiza el nombre si llega uno y devuelve el perfil."""
        ...


class PostgresProfileStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def sync_profile(self, user_id: UUID, full_name: str) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(UPSERT_PROFILE, (user_id, full_name)).fetchone()
        if row is None:
            raise RuntimeError("No se pudo sincronizar el perfil del usuario.")
        return dict(row)
