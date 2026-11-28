"""Aulas, miembros y temas en PostgreSQL. Único módulo que consulta estas tablas desde los routers."""
from typing import Any, Literal, Protocol
from uuid import UUID

import psycopg
from psycopg_pool import ConnectionPool

Access = Literal["owner", "member"]

# Columnas del tema que puede ver cualquier cliente. `material_text` NO está y no debe añadirse.
TOPIC_COLUMNS = "id, classroom_id, title, kind, scheduled_date, status, position, material_files"

CLASSROOM_COLUMNS = "c.id, c.name, c.subject, c.subject_area, c.grade_group, c.invite_code, p.full_name AS teacher_name"


class ClassroomError(Exception):
    """Error de negocio con el código de `ApiError` y su estado HTTP."""

    def __init__(self, code: str, status_code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message


class ClassroomRepository(Protocol):
    def list_for_user(self, user_id: UUID, role: str) -> list[dict[str, Any]]: ...
    def create(self, teacher_id: UUID, name: str, subject: str, subject_area: str, grade_group: str) -> UUID: ...
    def get_classroom(self, classroom_id: UUID) -> dict[str, Any] | None: ...
    def join(self, code: str, student_id: UUID) -> UUID: ...
    def regenerate_code(self, classroom_id: UUID, teacher_id: UUID) -> str: ...
    def get_access(self, classroom_id: UUID, user_id: UUID) -> Access | None: ...
    def list_topics(self, classroom_id: UUID) -> list[dict[str, Any]]: ...


def _map_sql_error(exc: psycopg.Error) -> ClassroomError | None:
    if exc.sqlstate == "42501":
        return ClassroomError("FORBIDDEN", 403, "No tienes permiso para esta acción.")
    if exc.sqlstate == "P0002":
        return ClassroomError("NOT_FOUND", 404, "El código de invitación no existe.")
    return None


class PostgresClassroomRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def list_for_user(self, user_id: UUID, role: str) -> list[dict[str, Any]]:
        base = f"SELECT {CLASSROOM_COLUMNS} FROM public.classrooms c JOIN public.profiles p ON p.id = c.teacher_id "
        if role == "teacher":
            sql = base + "WHERE c.teacher_id = %s ORDER BY c.created_at"
        else:
            sql = (
                base
                + "JOIN public.classroom_members m ON m.classroom_id = c.id "
                + "WHERE m.student_id = %s ORDER BY c.created_at"
            )
        with self._pool.connection() as conn:
            return [dict(r) for r in conn.execute(sql, (user_id,)).fetchall()]

    def create(self, teacher_id: UUID, name: str, subject: str, subject_area: str, grade_group: str) -> UUID:
        # `invite_code` lo asigna el trigger `classrooms_set_invite_code`.
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO public.classrooms (teacher_id, name, subject, subject_area, grade_group) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (teacher_id, name, subject, subject_area, grade_group),
            ).fetchone()
        if row is None:
            raise RuntimeError("No se pudo crear el aula.")
        return UUID(str(row["id"]))

    def get_classroom(self, classroom_id: UUID) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                f"SELECT {CLASSROOM_COLUMNS} FROM public.classrooms c "
                "JOIN public.profiles p ON p.id = c.teacher_id WHERE c.id = %s",
                (classroom_id,),
            ).fetchone()
        return dict(row) if row else None

    def join(self, code: str, student_id: UUID) -> UUID:
        try:
            with self._pool.connection() as conn:
                row = conn.execute(
                    "SELECT public.join_classroom(%s, %s) AS classroom_id", (code, student_id)
                ).fetchone()
        except psycopg.Error as exc:
            mapped = _map_sql_error(exc)
            if mapped:
                raise mapped from exc
            raise
        if row is None:
            raise RuntimeError("join_classroom no devolvió el aula.")
        return UUID(str(row["classroom_id"]))

    def regenerate_code(self, classroom_id: UUID, teacher_id: UUID) -> str:
        try:
            with self._pool.connection() as conn:
                row = conn.execute(
                    "SELECT public.regenerate_invite_code(%s, %s) AS code", (classroom_id, teacher_id)
                ).fetchone()
        except psycopg.Error as exc:
            mapped = _map_sql_error(exc)
            if mapped:
                raise mapped from exc
            raise
        if row is None:
            raise RuntimeError("regenerate_invite_code no devolvió el código.")
        return str(row["code"])

    def get_access(self, classroom_id: UUID, user_id: UUID) -> Access | None:
        with self._pool.connection() as conn:
            owner = conn.execute("SELECT teacher_id FROM public.classrooms WHERE id = %s", (classroom_id,)).fetchone()
            if owner is None:
                return None
            if UUID(str(owner["teacher_id"])) == user_id:
                return "owner"
            member = conn.execute(
                "SELECT 1 AS ok FROM public.classroom_members WHERE classroom_id = %s AND student_id = %s",
                (classroom_id, user_id),
            ).fetchone()
        return "member" if member else None

    def list_topics(self, classroom_id: UUID) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"SELECT {TOPIC_COLUMNS} FROM public.syllabus_topics WHERE classroom_id = %s ORDER BY position, title",
                (classroom_id,),
            ).fetchall()
        return [dict(r) for r in rows]
