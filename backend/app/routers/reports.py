from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.db import get_pool
from app.core.security import CurrentUser, get_current_teacher, get_current_user
from app.routers.classrooms import get_classroom_repository
from app.routers.games import get_games_repository
from app.schemas.reports import CreateStrategyRequest, CreateStrategyResponse, StudentReport
from app.schemas.teacher import ClassroomReport, TeacherClassroomSummary, TeacherOverviewResponse
from app.services import report_service
from app.services.classroom_repository import ClassroomRepository
from app.services.games_repository import GamesRepository
from app.services.reports_repository import PostgresReportsRepository, ReportsRepository

router = APIRouter(prefix="/api/reports", tags=["Reportes"])
teacher_router = APIRouter(prefix="/api/teacher", tags=["Docente"])

# Margen para estrategias "de hoy" con el reloj del navegador adelantado unos minutos.
_FUTURE_GRACE = timedelta(days=1)


def get_reports_repository() -> ReportsRepository:
    return PostgresReportsRepository(get_pool())


User = Annotated[CurrentUser, Depends(get_current_user)]
Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]
Reports = Annotated[ReportsRepository, Depends(get_reports_repository)]
Classrooms = Annotated[ClassroomRepository, Depends(get_classroom_repository)]
Games = Annotated[GamesRepository, Depends(get_games_repository)]


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _require_owner(classrooms: ClassroomRepository, classroom_id: UUID, teacher: CurrentUser) -> None:
    if classrooms.access(classroom_id, teacher.id) != "owner":
        raise _error(403, "FORBIDDEN", "Solo el docente de esta aula puede ver sus reportes.")


@router.get("/classroom/{classroom_id}", response_model=ClassroomReport)
def classroom_report(classroom_id: UUID, teacher: Teacher, reports: Reports, classrooms: Classrooms) -> ClassroomReport:
    _require_owner(classrooms, classroom_id, teacher)
    return report_service.build_classroom_report(classroom_id, reports.classroom_data(classroom_id), datetime.now(UTC))


@router.post("/classroom/{classroom_id}/strategies", response_model=CreateStrategyResponse, status_code=201)
def create_strategy(
    classroom_id: UUID, payload: CreateStrategyRequest, teacher: Teacher, reports: Reports, classrooms: Classrooms
) -> CreateStrategyResponse:
    """Registra una estrategia aplicada. Con ella el reporte mide el cambio del promedio 14 días después."""
    _require_owner(classrooms, classroom_id, teacher)
    description = payload.description.strip()
    if not description:
        raise _error(422, "VALIDATION_ERROR", "Describe la estrategia aplicada.")
    applied_at = payload.applied_at
    if applied_at is not None:
        if applied_at.tzinfo is None:
            applied_at = applied_at.replace(tzinfo=UTC)
        if applied_at > datetime.now(UTC) + _FUTURE_GRACE:
            raise _error(422, "VALIDATION_ERROR", "La fecha de la estrategia no puede ser futura.")
    if payload.topic_id is not None and not reports.topic_in_classroom(classroom_id, payload.topic_id):
        raise _error(404, "NOT_FOUND", "Ese tema no pertenece a esta aula.")
    return CreateStrategyResponse(strategy_id=reports.add_strategy(classroom_id, description, applied_at, payload.topic_id))


@router.get("/student/{student_id}", response_model=StudentReport)
def student_report(
    student_id: UUID, classroom_id: UUID, user: User, reports: Reports, classrooms: Classrooms, games: Games
) -> StudentReport:
    """Reporte individual: lo ve el docente dueño del aula o el propio alumno."""
    access = classrooms.access(classroom_id, user.id)
    if user.role == "teacher":
        if access != "owner":
            raise _error(403, "FORBIDDEN", "Solo el docente de esta aula puede ver este reporte.")
    elif user.id != student_id or access != "member":
        raise _error(403, "FORBIDDEN", "Solo puedes ver tu propio reporte.")
    data = reports.student_data(classroom_id, student_id)
    if data is None:
        raise _error(404, "NOT_FOUND", "Ese alumno no pertenece a esta aula.")
    ranking = games.leaderboard(classroom_id)
    rank = next((i + 1 for i, row in enumerate(ranking) if row["student_id"] == student_id), None)
    return report_service.build_student_report(classroom_id, data, rank, datetime.now(UTC))


@teacher_router.get("/overview", response_model=TeacherOverviewResponse)
def teacher_overview(teacher: Teacher, reports: Reports, classrooms: Classrooms) -> TeacherOverviewResponse:
    now = datetime.now(UTC)
    summaries: list[TeacherClassroomSummary] = []
    for room in classrooms.list_classrooms(teacher.id, "teacher"):
        average, at_risk, pending = report_service.overview_numbers(reports.classroom_data(room["id"]), now)
        summaries.append(
            TeacherClassroomSummary(
                id=room["id"],
                name=room["name"],
                subject=room["subject"],
                subject_area=room["subject_area"],
                grade_group=room["grade_group"],
                invite_code=room["invite_code"],
                student_count=room["student_count"],
                overall_avg=average,
                at_risk_count=at_risk,
                topics_pending_review=pending,
            )
        )
    return TeacherOverviewResponse(teacher_id=teacher.id, generated_at=now, classrooms=summaries)
