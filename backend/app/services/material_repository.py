"""Temas con material (`syllabus_topics.material_text` / `material_files`). Solo lo usa el router de Storage."""
import json
from typing import Any, Protocol
from uuid import UUID

from psycopg_pool import ConnectionPool


class MaterialRepository(Protocol):
    def get_topic(self, topic_id: UUID) -> dict[str, Any] | None:
        """`{id, classroom_id, teacher_id, material_files}` o None. Nunca devuelve `material_text`."""

    def is_member(self, classroom_id: UUID, student_id: UUID) -> bool: ...
    def append_material(self, topic_id: UUID, entry: dict[str, Any], text: str) -> None: ...
    def set_material(self, topic_id: UUID, files: list[dict[str, Any]], text: str) -> None: ...


class PostgresMaterialRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get_topic(self, topic_id: UUID) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """SELECT t.id, t.classroom_id, c.teacher_id, t.material_files
                   FROM public.syllabus_topics t JOIN public.classrooms c ON c.id = t.classroom_id
                   WHERE t.id = %s""",
                (topic_id,),
            ).fetchone()
        return dict(row) if row else None

    def is_member(self, classroom_id: UUID, student_id: UUID) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 AS ok FROM public.classroom_members WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, student_id),
            ).fetchone()
        return row is not None

    def append_material(self, topic_id: UUID, entry: dict[str, Any], text: str) -> None:
        """Añade el archivo y concatena el texto en una sola sentencia atómica (sin carreras entre subidas)."""
        with self._pool.connection() as conn:
            conn.execute(
                """UPDATE public.syllabus_topics
                   SET material_files = material_files || %s::jsonb,
                       material_text = CASE WHEN material_text = '' THEN %s
                                            WHEN %s = '' THEN material_text
                                            ELSE material_text || E'\n\n' || %s END
                   WHERE id = %s""",
                (json.dumps([entry]), text, text, text, topic_id),
            )

    def set_material(self, topic_id: UUID, files: list[dict[str, Any]], text: str) -> None:
        """Reemplaza `material_files` y `material_text` (al borrar un archivo se reconstruye el texto)."""
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE public.syllabus_topics SET material_files = %s::jsonb, material_text = %s WHERE id = %s",
                (json.dumps(files), text, topic_id),
            )
