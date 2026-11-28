from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, get_current_user
from app.schemas.profile import ProfileResponse

router = APIRouter(prefix="/api", tags=["Perfil"])


@router.get("/me", response_model=ProfileResponse)
def get_me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> ProfileResponse:
    """Perfil sincronizado del usuario (se crea en el primer acceso)."""
    return ProfileResponse(**user)
