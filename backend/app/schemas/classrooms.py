"""Perfil propio, aulas, miembros y temas (API_CONTRACT.md §3). Los nombres siguen las columnas de §1."""
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

Role = Literal["teacher", "student"]
SubjectArea = Literal["math", "reading", "science"]
TopicKind = Literal["cycle", "prerequisite"]
TopicStatus = Literal["pending", "taught", "review"]


class MeResponse(BaseModel):
    id: UUID
    role: Role
    full_name: str
    interests: dict[str, Any]
    onboarding_completed: bool


class MeUpdate(BaseModel):
    """Solo estos campos son editables. Cualquier otro (incluido `role`) se ignora."""

    full_name: str | None = Field(default=None, max_length=120)
    interests: dict[str, Any] | None = None
    onboarding_completed: bool | None = None


class ClassroomResponse(BaseModel):
    id: UUID
    name: str
    subject: str
    subject_area: SubjectArea
    grade_group: str
    teacher_id: UUID
    teacher_name: str
    created_at: datetime
    # Solo el docente dueño recibe el código de invitación y el número de alumnos.
    invite_code: str | None = None
    student_count: int | None = None


class ClassroomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=120)
    subject_area: SubjectArea
    grade_group: str = Field(min_length=1, max_length=60)


class ClassroomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=120)
    subject_area: SubjectArea | None = None
    grade_group: str | None = Field(default=None, min_length=1, max_length=60)


class InviteCodeResponse(BaseModel):
    invite_code: str


class JoinClassroomRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20)


class JoinClassroomResponse(BaseModel):
    classroom_id: UUID


class MemberResponse(BaseModel):
    student_id: UUID
    full_name: str
    joined_at: datetime
    bonus_points: int


class TopicResponse(BaseModel):
    """Fila de `syllabus_topics` sin `material_text`: el texto del material nunca sale del backend."""

    id: UUID
    classroom_id: UUID
    title: str
    kind: TopicKind
    scheduled_date: date | None
    status: TopicStatus
    position: int
    material_files: list[dict[str, Any]]


class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: TopicKind
    scheduled_date: date | None = None


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: TopicKind | None = None
    scheduled_date: date | None = None
    status: TopicStatus | None = None
    position: int | None = Field(default=None, ge=0)
