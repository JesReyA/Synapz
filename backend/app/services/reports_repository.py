"""Lectura de datos para los reportes del docente y escritura de estrategias. Consultas parametrizadas.

Solo se leen alumnos que siguen en el aula (join con `classroom_members`). La autorización la hace el router.
"""
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from psycopg_pool import ConnectionPool

from app.services.report_service import (
    ClassroomData,
    Member,
    ScoreEvent,
    StrategyInfo,
    StudentData,
    TopicInfo,
)


class ReportsRepository(Protocol):
    def classroom_data(self, classroom_id: UUID) -> ClassroomData: ...
    def student_data(self, classroom_id: UUID, student_id: UUID) -> StudentData | None: ...
    def topic_in_classroom(self, classroom_id: UUID, topic_id: UUID) -> bool: ...
    def add_strategy(self, classroom_id: UUID, description: str, applied_at: datetime | None, topic_id: UUID | None) -> UUID: ...


def _topic(row: dict[str, Any]) -> TopicInfo:
    return TopicInfo(row["id"], row["title"], row["kind"], row["status"])


def _strategy(row: dict[str, Any]) -> StrategyInfo:
    return StrategyInfo(row["id"], row["description"], row["applied_at"], row["topic_id"])


class PostgresReportsRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def _topics(self, conn: Any, classroom_id: UUID) -> list[TopicInfo]:
        rows = conn.execute(
            "SELECT id, title, kind, status FROM public.syllabus_topics WHERE classroom_id = %s ORDER BY position, title",
            (classroom_id,),
        ).fetchall()
        return [_topic(r) for r in rows]

    def _strategies(self, conn: Any, classroom_id: UUID) -> list[StrategyInfo]:
        rows = conn.execute(
            "SELECT id, description, applied_at, topic_id FROM public.strategies WHERE classroom_id = %s ORDER BY applied_at",
            (classroom_id,),
        ).fetchall()
        return [_strategy(r) for r in rows]

    def classroom_data(self, classroom_id: UUID) -> ClassroomData:
        with self._pool.connection() as conn:
            members = conn.execute(
                "SELECT m.student_id, p.full_name, m.joined_at FROM public.classroom_members m "
                "JOIN public.profiles p ON p.id = m.student_id WHERE m.classroom_id = %s ORDER BY p.full_name",
                (classroom_id,),
            ).fetchall()
            events = conn.execute(
                "SELECT e.student_id, e.topic_id, e.score::float AS score, e.recorded_at "
                "FROM public.topic_score_events e "
                "JOIN public.syllabus_topics t ON t.id = e.topic_id "
                "JOIN public.classroom_members m ON m.classroom_id = t.classroom_id AND m.student_id = e.student_id "
                "WHERE t.classroom_id = %s ORDER BY e.recorded_at",
                (classroom_id,),
            ).fetchall()
            activity = conn.execute(
                "SELECT a.student_id, max(a.day) AS day FROM public.activity_days a "
                "JOIN public.classroom_members m ON m.student_id = a.student_id WHERE m.classroom_id = %s "
                "GROUP BY a.student_id",
                (classroom_id,),
            ).fetchall()
            diagnostics = conn.execute(
                "SELECT student_id, count(*) FILTER (WHERE invalidated)::int AS invalidated, "
                "count(*) FILTER (WHERE jsonb_array_length(integrity_events) > 0)::int AS flagged "
                "FROM public.student_diagnostics WHERE classroom_id = %s GROUP BY student_id",
                (classroom_id,),
            ).fetchall()
            topics = self._topics(conn, classroom_id)
            strategies = self._strategies(conn, classroom_id)
        return ClassroomData(
            members=[Member(r["student_id"], r["full_name"], r["joined_at"]) for r in members],
            topics=topics,
            events=[ScoreEvent(r["student_id"], r["topic_id"], r["score"], r["recorded_at"]) for r in events],
            last_activity={r["student_id"]: r["day"] for r in activity},
            invalidated={r["student_id"]: r["invalidated"] for r in diagnostics},
            integrity_flags=sum(r["flagged"] for r in diagnostics),
            strategies=strategies,
        )

    def student_data(self, classroom_id: UUID, student_id: UUID) -> StudentData | None:
        with self._pool.connection() as conn:
            member = conn.execute(
                "SELECT m.student_id, p.full_name, m.joined_at, p.interests FROM public.classroom_members m "
                "JOIN public.profiles p ON p.id = m.student_id WHERE m.classroom_id = %s AND m.student_id = %s",
                (classroom_id, student_id),
            ).fetchone()
            if member is None:
                return None
            events = conn.execute(
                "SELECT e.student_id, e.topic_id, e.score::float AS score, e.recorded_at "
                "FROM public.topic_score_events e JOIN public.syllabus_topics t ON t.id = e.topic_id "
                "WHERE t.classroom_id = %s AND e.student_id = %s ORDER BY e.recorded_at",
                (classroom_id, student_id),
            ).fetchall()
            diagnostics = conn.execute(
                "SELECT type, score::float AS score, invalidated FROM public.student_diagnostics "
                "WHERE classroom_id = %s AND student_id = %s ORDER BY created_at DESC",
                (classroom_id, student_id),
            ).fetchall()
            reading = conn.execute(
                "SELECT best_audio_score::float AS score FROM public.reading_sessions "
                "WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, student_id),
            ).fetchall()
            feyn = conn.execute(
                "SELECT topic_id, mastered, struggles FROM public.feyn_sessions WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, student_id),
            ).fetchall()
            games = conn.execute(
                "SELECT count(*)::int AS games, COALESCE(max(points), 0)::int AS best FROM public.math_game_scores "
                "WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, student_id),
            ).fetchone()
            topics = self._topics(conn, classroom_id)
            strategies = self._strategies(conn, classroom_id)
        assert games is not None
        return StudentData(
            member=Member(member["student_id"], member["full_name"], member["joined_at"]),
            interests=member["interests"],
            topics=topics,
            events=[ScoreEvent(r["student_id"], r["topic_id"], r["score"], r["recorded_at"]) for r in events],
            diagnostics=diagnostics,
            reading_audio_scores=[r["score"] for r in reading],
            feyn_sessions=feyn,
            games=games["games"],
            best_points=games["best"],
            strategies=strategies,
        )

    def topic_in_classroom(self, classroom_id: UUID, topic_id: UUID) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 AS ok FROM public.syllabus_topics WHERE id = %s AND classroom_id = %s", (topic_id, classroom_id)
            ).fetchone()
        return row is not None

    def add_strategy(
        self, classroom_id: UUID, description: str, applied_at: datetime | None, topic_id: UUID | None
    ) -> UUID:
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO public.strategies (classroom_id, topic_id, description, applied_at) "
                "VALUES (%s, %s, %s, COALESCE(%s, now())) RETURNING id",
                (classroom_id, topic_id, description, applied_at),
            ).fetchone()
        assert row is not None
        return row["id"]
