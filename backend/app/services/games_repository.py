"""Juego rápido, ranking y puntos extra en PostgreSQL (Foundathyon). Consultas parametrizadas.

La autorización (miembro o dueño del aula) la hace el router con `ClassroomRepository.access`.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.services import learning_events
from app.services.quick_game_service import TopicSource

# Tope del texto de material que se manda a Gemini para redactar preguntas.
_MATERIAL_CHARS = 12_000


@dataclass(frozen=True)
class GameRow:
    id: UUID
    classroom_id: UUID
    student_id: UUID
    duration_seconds: int
    questions: list[dict[str, Any]]
    answers: list[dict[str, Any]]
    created_at: datetime
    submitted_at: datetime | None


@dataclass(frozen=True)
class SavedScore:
    points: int
    correct: int
    total: int


class GamesRepository(Protocol):
    def topic_sources(self, classroom_id: UUID) -> list[TopicSource]: ...
    def create_game(
        self, classroom_id: UUID, student_id: UUID, duration_seconds: int, questions: list[dict[str, Any]]
    ) -> tuple[UUID, datetime]: ...
    def get_game(self, game_id: UUID) -> GameRow | None: ...
    def append_answer(self, game_id: UUID, expected_len: int, answer: dict[str, Any]) -> bool: ...
    def finalize_game(
        self,
        game: GameRow,
        points: int,
        correct: int,
        total: int,
        duration_ms: int,
        topic_scores: list[tuple[UUID, float]],
    ) -> bool: ...
    def saved_score(self, game_id: UUID, student_id: UUID) -> SavedScore | None: ...
    def leaderboard(self, classroom_id: UUID) -> list[dict[str, Any]]: ...
    def grant_bonus(
        self, classroom_id: UUID, student_id: UUID, teacher_id: UUID, points: int, reason: str
    ) -> tuple[int, int] | None: ...


def _game(row: dict[str, Any]) -> GameRow:
    return GameRow(
        id=row["id"],
        classroom_id=row["classroom_id"],
        student_id=row["student_id"],
        duration_seconds=row["duration_seconds"],
        questions=row["questions"],
        answers=row["answers"],
        created_at=row["created_at"],
        submitted_at=row["submitted_at"],
    )


class PostgresGamesRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def topic_sources(self, classroom_id: UUID) -> list[TopicSource]:
        """Temas del ciclo con material: de ahí salen las preguntas de tema."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT id, title, left(material_text, %s) AS material FROM public.syllabus_topics "
                "WHERE classroom_id = %s AND kind = 'cycle' AND btrim(material_text) <> '' ORDER BY position",
                (_MATERIAL_CHARS, classroom_id),
            ).fetchall()
        return [TopicSource(str(r["id"]), r["title"], r["material"]) for r in rows]

    def create_game(
        self, classroom_id: UUID, student_id: UUID, duration_seconds: int, questions: list[dict[str, Any]]
    ) -> tuple[UUID, datetime]:
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO public.quick_games (classroom_id, student_id, duration_seconds, questions) "
                "VALUES (%s, %s, %s, %s) RETURNING id, created_at",
                (classroom_id, student_id, duration_seconds, Jsonb(questions)),
            ).fetchone()
        assert row is not None
        return row["id"], row["created_at"]

    def get_game(self, game_id: UUID) -> GameRow | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT id, classroom_id, student_id, duration_seconds, questions, answers, created_at, submitted_at "
                "FROM public.quick_games WHERE id = %s",
                (game_id,),
            ).fetchone()
        return None if row is None else _game(row)

    def append_answer(self, game_id: UUID, expected_len: int, answer: dict[str, Any]) -> bool:
        """Añade la respuesta solo si nadie más respondió entre la lectura y la escritura (control optimista)."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "UPDATE public.quick_games SET answers = answers || %s "
                "WHERE id = %s AND submitted_at IS NULL AND jsonb_array_length(answers) = %s RETURNING id",
                (Jsonb([answer]), game_id, expected_len),
            ).fetchone()
        return row is not None

    def finalize_game(
        self,
        game: GameRow,
        points: int,
        correct: int,
        total: int,
        duration_ms: int,
        topic_scores: list[tuple[UUID, float]],
    ) -> bool:
        """Cierra la partida y guarda puntaje, puntajes por tema y día activo en una transacción. `False` si ya estaba cerrada."""
        with self._pool.connection() as conn:
            closed = conn.execute(
                "UPDATE public.quick_games SET submitted_at = now() WHERE id = %s AND submitted_at IS NULL RETURNING id",
                (game.id,),
            ).fetchone()
            if closed is None:
                return False
            conn.execute(
                "INSERT INTO public.math_game_scores (classroom_id, student_id, game_id, points, correct, total, duration_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (student_id, game_id) DO NOTHING",
                (game.classroom_id, game.student_id, game.id, points, correct, total, duration_ms),
            )
            for topic_id, score in topic_scores:
                learning_events.record_topic_score(conn, game.student_id, topic_id, score, "quiz")
            learning_events.record_activity(conn, game.student_id)
        return True

    def saved_score(self, game_id: UUID, student_id: UUID) -> SavedScore | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT points, correct, total FROM public.math_game_scores WHERE game_id = %s AND student_id = %s",
                (game_id, student_id),
            ).fetchone()
        return None if row is None else SavedScore(row["points"], row["correct"], row["total"])

    def leaderboard(self, classroom_id: UUID) -> list[dict[str, Any]]:
        """Todos los alumnos del aula con puntos del juego rápido más puntos extra, de mayor a menor."""
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT m.student_id, p.full_name, (COALESCE(s.pts, 0) + m.bonus_points)::int AS points "
                "FROM public.classroom_members m "
                "JOIN public.profiles p ON p.id = m.student_id "
                "LEFT JOIN (SELECT student_id, SUM(points) AS pts FROM public.math_game_scores "
                "           WHERE classroom_id = %(c)s GROUP BY student_id) s ON s.student_id = m.student_id "
                "WHERE m.classroom_id = %(c)s "
                "ORDER BY points DESC, p.full_name, m.student_id",
                {"c": classroom_id},
            ).fetchall()

    def grant_bonus(
        self, classroom_id: UUID, student_id: UUID, teacher_id: UUID, points: int, reason: str
    ) -> tuple[int, int] | None:
        """Suma los puntos extra y deja el evento. Devuelve `(bonus_points, total_points)` o `None` si no es miembro."""
        with self._pool.connection() as conn:
            member = conn.execute(
                "UPDATE public.classroom_members SET bonus_points = bonus_points + %s "
                "WHERE classroom_id = %s AND student_id = %s RETURNING bonus_points",
                (points, classroom_id, student_id),
            ).fetchone()
            if member is None:
                return None
            conn.execute(
                "INSERT INTO public.bonus_point_events (classroom_id, student_id, teacher_id, points, reason) "
                "VALUES (%s, %s, %s, %s, %s)",
                (classroom_id, student_id, teacher_id, points, reason),
            )
            played = conn.execute(
                "SELECT COALESCE(SUM(points), 0)::int AS pts FROM public.math_game_scores "
                "WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, student_id),
            ).fetchone()
        assert played is not None
        bonus = int(member["bonus_points"])
        return bonus, bonus + int(played["pts"])
