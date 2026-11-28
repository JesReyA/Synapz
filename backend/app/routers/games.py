from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.db import get_pool
from app.core.security import CurrentUser, get_current_student, get_current_teacher, get_current_user
from app.routers.classrooms import get_classroom_repository
from app.schemas.games import (
    GrantBonusPointsRequest,
    GrantBonusPointsResponse,
    QuickGameAnswerRequest,
    QuickGameAnswerResponse,
    QuickGameQuestion,
    QuickGameResponse,
    SubmitQuickGameRequest,
    SubmitQuickGameResponse,
)
from app.schemas.social import LeaderboardEntry, LeaderboardResponse
from app.services import gemini_service, quick_game_service as qg
from app.services.classroom_repository import ClassroomRepository
from app.services.games_repository import GameRow, GamesRepository, PostgresGamesRepository

router = APIRouter(prefix="/api/math", tags=["Matemáticas y juegos"])
bonus_router = APIRouter(prefix="/api/classrooms", tags=["Aulas"])


def get_games_repository() -> GamesRepository:
    return PostgresGamesRepository(get_pool())


User = Annotated[CurrentUser, Depends(get_current_user)]
Student = Annotated[CurrentUser, Depends(get_current_student)]
Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]
Games = Annotated[GamesRepository, Depends(get_games_repository)]
Classrooms = Annotated[ClassroomRepository, Depends(get_classroom_repository)]


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _own_game(games: GamesRepository, game_id: UUID, student: CurrentUser) -> GameRow:
    game = games.get_game(game_id)
    # Una partida ajena se informa igual que una inexistente.
    if game is None or game.student_id != student.id:
        raise _error(404, "NOT_FOUND", "No encontramos la partida.")
    return game


def _entries(rows: list[dict[str, Any]], me: UUID | None) -> list[LeaderboardEntry]:
    return [
        LeaderboardEntry(
            student_id=r["student_id"],
            name=qg.abbreviate_name(str(r["full_name"])),
            points=int(r["points"]),
            is_me=me is not None and r["student_id"] == me,
        )
        for r in rows
    ]


# --- Juego rápido (§2.7) -----------------------------------------------------------------------


@router.get("/quick-game", response_model=QuickGameResponse)
def start_quick_game(
    classroom_id: UUID,
    student: Student,
    games: Games,
    classrooms: Classrooms,
    count: Annotated[int, Query(ge=1, le=50)] = qg.DEFAULT_QUESTIONS,
) -> QuickGameResponse:
    if classrooms.access(classroom_id, student.id) != "member":
        raise _error(403, "FORBIDDEN", "No perteneces a esta aula.")
    questions = qg.build_questions(count, games.topic_sources(classroom_id), gemini_service.generate_topic_questions)
    game_id, _ = games.create_game(classroom_id, student.id, qg.QUICK_GAME_SECONDS, questions)
    return QuickGameResponse(
        game_id=game_id,
        duration_seconds=qg.QUICK_GAME_SECONDS,
        questions=[QuickGameQuestion.model_validate(qg.public_question(q)) for q in questions],
    )


@router.post("/quick-game/{game_id}/answer", response_model=QuickGameAnswerResponse)
def answer_quick_game(
    game_id: UUID, payload: QuickGameAnswerRequest, student: Student, games: Games
) -> QuickGameAnswerResponse:
    """Registra una respuesta y dice si fue correcta. Cada pregunta se contesta una sola vez."""
    game = _own_game(games, game_id, student)
    now = datetime.now(UTC)
    if game.submitted_at is not None or (now - game.created_at).total_seconds() > game.duration_seconds + qg.END_GRACE_SECONDS:
        raise _error(422, "VALIDATION_ERROR", "La partida ya terminó.")
    question = next((q for q in game.questions if q["id"] == payload.question_id), None)
    if question is None:
        raise _error(422, "VALIDATION_ERROR", "Esa pregunta no es de esta partida.")
    if any(a["question_id"] == payload.question_id for a in game.answers):
        raise _error(422, "VALIDATION_ERROR", "Ya respondiste esa pregunta.")

    previous = datetime.fromisoformat(game.answers[-1]["at"]) if game.answers else game.created_at
    gap_ms = int((now - previous).total_seconds() * 1000)
    stored = {
        "question_id": payload.question_id,
        "choice_index": payload.choice_index,
        "response_ms": qg.effective_response_ms(payload.response_ms, gap_ms),
        "at": now.isoformat(),
    }
    if not games.append_answer(game.id, len(game.answers), stored):
        raise _error(409, "VALIDATION_ERROR", "La respuesta anterior aún se está guardando. Inténtalo de nuevo.")
    return QuickGameAnswerResponse(correct=question["correct_index"] == payload.choice_index)


@router.post("/quick-game/submit", response_model=SubmitQuickGameResponse)
def submit_quick_game(payload: SubmitQuickGameRequest, student: Student, games: Games) -> SubmitQuickGameResponse:
    """Cierra la partida. Los puntos se calculan aquí con las respuestas guardadas, no con lo que diga el cliente."""
    game = _own_game(games, payload.game_id, student)
    points, correct, total = qg.tally(game.questions, game.answers)
    if game.answers:
        last = datetime.fromisoformat(game.answers[-1]["at"])
        duration_ms = min(game.duration_seconds * 1000, max(0, int((last - game.created_at).total_seconds() * 1000)))
    else:
        duration_ms = 0
    # `finalize_game` es idempotente: si ya estaba cerrada se devuelve el puntaje guardado.
    scores = [(UUID(topic), score) for topic, score in qg.topic_scores(game.questions, game.answers)]
    if not games.finalize_game(game, points, correct, total, duration_ms, scores):
        saved = games.saved_score(game.id, student.id)
        if saved is not None:
            points, correct, total = saved.points, saved.correct, saved.total
    rows = games.leaderboard(game.classroom_id)
    rank = next((i + 1 for i, r in enumerate(rows) if r["student_id"] == student.id), len(rows) + 1)
    return SubmitQuickGameResponse(points=points, correct=correct, total=total, rank=rank)


# --- Ranking (§2.11) ---------------------------------------------------------------------------


@router.get("/leaderboard", response_model=LeaderboardResponse)
def get_leaderboard(classroom_id: UUID, user: User, games: Games, classrooms: Classrooms) -> LeaderboardResponse:
    access = classrooms.access(classroom_id, user.id)
    allowed = (user.role == "teacher" and access == "owner") or (user.role == "student" and access == "member")
    if not allowed:
        raise _error(403, "FORBIDDEN", "No tienes acceso al ranking de esta aula.")
    # Para el docente `is_me` es siempre falso: no aparece en el ranking.
    me = user.id if user.role == "student" else None
    return LeaderboardResponse(
        classroom_id=classroom_id,
        generated_at=datetime.now(UTC),
        entries=_entries(games.leaderboard(classroom_id), me),
    )


# --- Puntos extra (§2.16) ----------------------------------------------------------------------


@bonus_router.post("/{classroom_id}/bonus-points", response_model=GrantBonusPointsResponse)
def grant_bonus_points(
    classroom_id: UUID,
    payload: GrantBonusPointsRequest,
    teacher: Teacher,
    games: Games,
    classrooms: Classrooms,
) -> GrantBonusPointsResponse:
    if classrooms.access(classroom_id, teacher.id) != "owner":
        raise _error(403, "FORBIDDEN", "Solo el docente de esta aula puede otorgar puntos extra.")
    reason = payload.reason.strip()
    if not reason:
        raise _error(422, "VALIDATION_ERROR", "Escribe el motivo de los puntos extra.")
    totals = games.grant_bonus(classroom_id, payload.student_id, teacher.id, payload.points, reason)
    if totals is None:
        raise _error(404, "NOT_FOUND", "Ese alumno no pertenece a esta aula.")
    return GrantBonusPointsResponse(student_id=payload.student_id, bonus_points=totals[0], total_points=totals[1])
