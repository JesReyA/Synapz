"""Material de los temas. Espejo de API_CONTRACT.md §2.1."""
from uuid import UUID

from pydantic import BaseModel, Field


class UploadMaterialResponse(BaseModel):
    material_id: UUID
    topic_id: UUID
    filename: str
    mime: str
    extracted_chars: int
    page_count: int
    preview: str = Field(max_length=300)
    warnings: list[str] = []


class TopicMaterialOut(BaseModel):
    """Archivo adjunto con URL firmada. Nunca incluye `material_text`."""

    id: str
    filename: str
    mime: str
    chars: int = 0
    size: int = 0
    url: str | None = None


class TopicMaterialsResponse(BaseModel):
    topic_id: UUID
    expires_in: int
    files: list[TopicMaterialOut]
