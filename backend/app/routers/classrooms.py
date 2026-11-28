from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import CurrentUser, get_current_student, get_current_teacher, get_current_user
from app.core.db import get_pool
from app.schemas.classrooms import (
    ClassroomOut,
    CreateClassroomRequest,
    InviteCodeResponse,
    JoinClassroomRequest,
    JoinClassroomResponse,
    TopicOut,
)
from app.services.classroom_repository import ClassroomError, ClassroomRepository, PostgresClassroomRepository

router = APIRouter(prefix="/api/classrooms", tags=["Aulas"])


def get_classroom_repository() -> ClassroomRepository:
    return PostgresClassroomRepository(get_pool())


Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]
AnyUser = Annotated[CurrentUser, Depends(get_current_user)]
Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]
Student = Annotated[CurrentUser, Depends(get_current_student)]


def _http(exc: ClassroomError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message})


def _forbidden() -> HTTPException:
    return HTTPException(
        status_code=403, detail={"code": "FORBIDDEN", "message": "No perteneces a esta aula."}
    )


@router.get("", response_model=list[ClassroomOut])
def list_classrooms(user: AnyUser, repo: Repo) -> list[dict]:
    """Docente: las aulas que creó. Alumno: aquellas donde es miembro."""
    return repo.list_for_user(user["id"], user["role"])


@router.post("", response_model=ClassroomOut, status_code=201)
def create_classroom(payload: CreateClassroomRequest, teacher: Teacher, repo: Repo) -> dict:
    classroom_id = repo.create(
        teacher["id"], payload.name.strip(), payload.subject.strip(), payload.subject_area, payload.grade_group.strip()
    )
    classroom = repo.get_classroom(classroom_id)
    if classroom is None:
        raise HTTPException(status_code=500, detail={"code": "INTERNAL", "message": "No se pudo crear el aula."})
    return classroom


@router.post("/join", response_model=JoinClassroomResponse)
def join_classroom(payload: JoinClassroomRequest, student: Student, repo: Repo) -> JoinClassroomResponse:
    """Une al alumno con `public.join_classroom(p_code, p_student_id)`. El id sale del token, nunca del cuerpo."""
    try:
        return JoinClassroomResponse(classroom_id=repo.join(payload.code, student["id"]))
    except ClassroomError as exc:
        raise _http(exc) from exc


@router.post("/{classroom_id}/invite-code", response_model=InviteCodeResponse)
def regenerate_invite_code(classroom_id: UUID, teacher: Teacher, repo: Repo) -> InviteCodeResponse:
    """Regenera el código con `public.regenerate_invite_code(p_classroom_id, p_teacher_id)`."""
    try:
        return InviteCodeResponse(invite_code=repo.regenerate_code(classroom_id, teacher["id"]))
    except ClassroomError as exc:
        raise _http(exc) from exc


@router.get("/{classroom_id}/topics", response_model=list[TopicOut])
def list_topics(classroom_id: UUID, user: AnyUser, repo: Repo) -> list[dict]:
    """Temario del aula para su docente dueño o sus alumnos miembros. Sin `material_text`."""
    if repo.get_access(classroom_id, user["id"]) is None:
        raise _forbidden()
    return repo.list_topics(classroom_id)
