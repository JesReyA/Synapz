"""Eventos de aprendizaje que escriben los endpoints de Feyn y lecciones (`activity_days`, `topic_score_events`, `feyn_sessions`)."""
from typing import Protocol
from uuid import UUID

from psycopg_pool import ConnectionPool

from app.services import learning_events

# Dominio demostrado a partir del cual, sin conceptos faltantes, el tema queda dominado (igual que el cliente).
FEYN_MASTERED_FROM = 85


class EventsRepository(Protocol):
    def record_activity(self, student_id: UUID) -> None: ...
    def record_feyn_result(
        self, student_id: UUID, classroom_id: UUID, topic_id: UUID, score: float, missing_concepts: list[str]
    ) -> None: ...


class PostgresEventsRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def record_activity(self, student_id: UUID) -> None:
        with self._pool.connection() as conn:
            learning_events.record_activity(conn, student_id)

    def record_feyn_result(
        self, student_id: UUID, classroom_id: UUID, topic_id: UUID, score: float, missing_concepts: list[str]
    ) -> None:
        """Una evaluación de Feyn: puntaje del tema, sesión (dominio y dificultades) y día activo."""
        mastered = score >= FEYN_MASTERED_FROM and not missing_concepts
        struggles = [c.strip()[:120] for c in missing_concepts if c.strip()][:10]
        with self._pool.connection() as conn:
            learning_events.record_topic_score(conn, student_id, topic_id, score, "feyn")
            updated = conn.execute(
                "UPDATE public.feyn_sessions SET coverage = %s, mastered = mastered OR %s, struggles = %s "
                "WHERE student_id = %s AND topic_id = %s RETURNING id",
                (round(score / 100, 4), mastered, struggles, student_id, topic_id),
            ).fetchone()
            if updated is None:
                conn.execute(
                    "INSERT INTO public.feyn_sessions (student_id, classroom_id, topic_id, coverage, mastered, struggles) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (student_id, classroom_id, topic_id, round(score / 100, 4), mastered, struggles),
                )
            learning_events.record_activity(conn, student_id)
