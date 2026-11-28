from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.core.db import get_pool
from app.core.security import CurrentUser, get_current_student, get_current_teacher, get_current_user
from app.schemas.classrooms import (
    ClassroomCreate,
    ClassroomResponse,
    ClassroomUpdate,
    InviteCodeResponse,
    JoinClassroomRequest,
    JoinClassroomResponse,
    MemberResponse,
    MeResponse,
    MeUpdate,
    TopicCreate,
    TopicResponse,
    TopicUpdate,
)
from app.services.events_repository import EventsRepository, PostgresEventsRepository
from app.services.classroom_repository import (
    ClassroomForbidden,
    ClassroomNotFound,
    ClassroomRepository,
    PostgresClassroomRepository,
)

me_router = APIRouter(prefix="/api/me", tags=["Perfil"])
router = APIRouter(prefix="/api/classrooms", tags=["Aulas"])


def get_classroom_repository() -> ClassroomRepository:
    return PostgresClassroomRepository(get_pool())


def get_events_repository() -> EventsRepository:
    return PostgresEventsRepository(get_pool())


User = Annotated[CurrentUser, Depends(get_current_user)]
Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]
Student = Annotated[CurrentUser, Depends(get_current_student)]
Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]


def _forbidden() -> HTTPException:
    return HTTPException(403, {"code": "FORBIDDEN", "message": "No tienes acceso a esta aula."})


def _not_found(what: str) -> HTTPException:
    return HTTPException(404, {"code": "NOT_FOUND", "message": f"No encontramos {what}."})


def _require_owner(repo: ClassroomRepository, classroom_id: UUID, user: CurrentUser) -> None:
    if repo.access(classroom_id, user.id) != "owner":
        raise _forbidden()


def _require_access(repo: ClassroomRepository, classroom_id: UUID, user: CurrentUser) -> str:
    access = repo.access(classroom_id, user.id)
    if access is None:
        raise _forbidden()
    return access


def _changes(payload: BaseModel, nullable: tuple[str, ...] = ()) -> dict[str, Any]:
    """Campos enviados por el cliente. Un `null` solo se acepta en las columnas que lo permiten."""
    data = payload.model_dump(exclude_unset=True)
    return {k: v for k, v in data.items() if v is not None or k in nullable}


def _view(row: dict[str, Any], *, owner: bool) -> ClassroomResponse:
    """Solo el docente dueño ve el código de invitación y el número de alumnos."""
    data = dict(row)
    if not owner:
        data["invite_code"] = None
        data["student_count"] = None
    return ClassroomResponse.model_validate(data)


# --- /api/me --------------------------------------------------------------------------------------


@me_router.get("", response_model=MeResponse)
def get_me(user: User, repo: Repo) -> MeResponse:
    return MeResponse.model_validate(repo.get_me(user.id))


@me_router.patch("", response_model=MeResponse)
def update_me(payload: MeUpdate, user: User, repo: Repo) -> MeResponse:
    # `exclude_unset`: solo cambia lo que el cliente envió. `role` no existe en el modelo, así que se ignora.
    return MeResponse.model_validate(repo.update_me(user.id, _changes(payload)))


# --- /api/classrooms ------------------------------------------------------------------------------


@router.get("", response_model=list[ClassroomResponse])
def list_classrooms(user: User, repo: Repo) -> list[ClassroomResponse]:
    owner = user.role == "teacher"
    return [_view(row, owner=owner) for row in repo.list_classrooms(user.id, user.role)]


@router.post("", response_model=ClassroomResponse, status_code=201)
def create_classroom(payload: ClassroomCreate, teacher: Teacher, repo: Repo) -> ClassroomResponse:
    return _view(repo.create_classroom(teacher.id, payload.model_dump()), owner=True)


@router.post("/join", response_model=JoinClassroomResponse)
def join_classroom(payload: JoinClassroomRequest, student: Student, repo: Repo) -> JoinClassroomResponse:
    try:
        return JoinClassroomResponse(classroom_id=repo.join_classroom(payload.code, student.id))
    except ClassroomNotFound as exc:
        raise _not_found("un aula con ese código") from exc
    except ClassroomForbidden as exc:
        raise _forbidden() from exc


@router.patch("/{classroom_id}", response_model=ClassroomResponse)
def update_classroom(classroom_id: UUID, payload: ClassroomUpdate, teacher: Teacher, repo: Repo) -> ClassroomResponse:
    _require_owner(repo, classroom_id, teacher)
    return _view(repo.update_classroom(classroom_id, _changes(payload)), owner=True)


@router.delete("/{classroom_id}", status_code=204)
def delete_classroom(classroom_id: UUID, teacher: Teacher, repo: Repo) -> Response:
    _require_owner(repo, classroom_id, teacher)
    repo.delete_classroom(classroom_id)
    return Response(status_code=204)


@router.post("/{classroom_id}/invite-code", response_model=InviteCodeResponse)
def regenerate_invite_code(classroom_id: UUID, teacher: Teacher, repo: Repo) -> InviteCodeResponse:
    try:
        return InviteCodeResponse(invite_code=repo.regenerate_invite_code(classroom_id, teacher.id))
    except ClassroomForbidden as exc:
        raise _forbidden() from exc


@router.get("/{classroom_id}/members", response_model=list[MemberResponse])
def list_members(classroom_id: UUID, teacher: Teacher, repo: Repo) -> list[MemberResponse]:
    _require_owner(repo, classroom_id, teacher)
    return [MemberResponse.model_validate(row) for row in repo.list_members(classroom_id)]


@router.get("/{classroom_id}/topics", response_model=list[TopicResponse])
def list_topics(classroom_id: UUID, user: User, repo: Repo) -> list[TopicResponse]:
    _require_access(repo, classroom_id, user)
    return [TopicResponse.model_validate(row) for row in repo.list_topics(classroom_id)]


@router.post("/{classroom_id}/topics", response_model=TopicResponse, status_code=201)
def create_topic(classroom_id: UUID, payload: TopicCreate, teacher: Teacher, repo: Repo) -> TopicResponse:
    _require_owner(repo, classroom_id, teacher)
    return TopicResponse.model_validate(repo.create_topic(classroom_id, payload.model_dump()))


@router.patch("/{classroom_id}/topics/{topic_id}", response_model=TopicResponse)
def update_topic(
    classroom_id: UUID, topic_id: UUID, payload: TopicUpdate, teacher: Teacher, repo: Repo
) -> TopicResponse:
    _require_owner(repo, classroom_id, teacher)
    try:
        return TopicResponse.model_validate(
            repo.update_topic(classroom_id, topic_id, _changes(payload, nullable=("scheduled_date",)))
        )
    except ClassroomNotFound as exc:
        raise _not_found("el tema") from exc


@router.delete("/{classroom_id}/topics/{topic_id}", status_code=204)
def delete_topic(classroom_id: UUID, topic_id: UUID, teacher: Teacher, repo: Repo) -> Response:
    _require_owner(repo, classroom_id, teacher)
    try:
        repo.delete_topic(classroom_id, topic_id)
    except ClassroomNotFound as exc:
        raise _not_found("el tema") from exc
    return Response(status_code=204)
