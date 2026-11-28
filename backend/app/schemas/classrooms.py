"""Aulas y temas. Espejo de API_CONTRACT.md §1 y §3."""
import datetime as dt
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

SubjectArea = Literal["math", "reading", "science"]


class ClassroomOut(BaseModel):
    id: UUID
    name: str
    subject: str
    subject_area: SubjectArea
    grade_group: str
    invite_code: str
    teacher_name: str


class CreateClassroomRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=120)
    subject_area: SubjectArea
    grade_group: str = Field(min_length=1, max_length=40)


class JoinClassroomRequest(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class JoinClassroomResponse(BaseModel):
    classroom_id: UUID


class InviteCodeResponse(BaseModel):
    invite_code: str


class TopicOut(BaseModel):
    """Tema del temario. Nunca incluye `material_text`: solo lo lee el backend."""

    id: UUID
    classroom_id: UUID
    title: str
    kind: Literal["cycle", "prerequisite"]
    scheduled_date: dt.date | None = None
    status: Literal["pending", "taught", "review"]
    position: int
    material_files: list[dict[str, Any]]
