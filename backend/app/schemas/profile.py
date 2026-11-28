"""Perfil del usuario autenticado. Espejo de API_CONTRACT.md §3 (`GET /api/me`)."""
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

Role = Literal["teacher", "student"]


class ProfileResponse(BaseModel):
    id: UUID
    role: Role
    full_name: str
    interests: dict[str, Any]
    onboarding_completed: bool
