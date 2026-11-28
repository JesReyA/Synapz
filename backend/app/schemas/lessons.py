"""Lección adaptada (API_CONTRACT.md §2.2)."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Modality = Literal["visual", "reading", "auditory"]


class Grounding(BaseModel):
    source_id: UUID
    topic_id: UUID
    quote: str = Field(max_length=200)


class AdaptLessonRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    modality: Modality
    previous_modality: Modality | None = None


class LessonBlock(BaseModel):
    heading: str
    body: str
    visual_description: str | None = None


class AdaptLessonResponse(BaseModel):
    topic_id: UUID
    modality: Modality
    title: str
    blocks: list[LessonBlock] = Field(min_length=1)
    narration_script: str | None = None
    mnemonic_song: str | None = None
    interests_used: list[str]
    grounding: list[Grounding] = Field(min_length=1)


class LessonDraft(BaseModel):
    """Salida estructurada de Gemini. El servidor la valida y construye la respuesta pública."""

    title: str = Field(description="Título corto de la lección, con el nombre del tema.")
    blocks: list[LessonBlock] = Field(description="Entre 3 y 5 bloques que explican el tema.")
    narration_script: str = Field(default="", description="Guion narrado. Solo en modalidad auditiva; si no, vacío.")
    mnemonic_song: str = Field(default="", description="Rima o canción corta para recordar. Solo en modalidad auditiva.")
    interests_used: list[str] = Field(description="Gustos del alumno que se usaron en los ejemplos (de la lista dada).")
    quotes: list[str] = Field(
        description="Entre 1 y 3 citas TEXTUALES del material del profesor (máx. 200 caracteres cada una) en las que se apoya la lección."
    )
