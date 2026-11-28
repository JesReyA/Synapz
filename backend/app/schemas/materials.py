"""Subida de material del docente (API_CONTRACT.md §2.1)."""
from uuid import UUID

from pydantic import BaseModel, Field


class UploadMaterialResponse(BaseModel):
    material_id: UUID
    topic_id: UUID
    filename: str
    mime: str
    extracted_chars: int
    page_count: int  # páginas o diapositivas
    preview: str = Field(max_length=300)
    warnings: list[str] = []
