"""Perfil propio, aulas, miembros y temas en PostgreSQL (Foundathyon).

Único módulo que ejecuta estas consultas. Todas son parametrizadas; los nombres de columna de los UPDATE salen de
una lista fija, nunca del cliente. La autorización (dueño o miembro) se resuelve aquí con el UUID del token.
"""
from typing import Any, Literal, Protocol
from uuid import UUID

from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

Access = Literal["owner", "member"]

_PROFILE_FIELDS = ("full_name", "interests", "onboarding_completed")
_CLASSROOM_FIELDS = ("name", "subject", "subject_area", "grade_group")
_TOPIC_FIELDS = ("title", "kind", "scheduled_date", "status", "position")

_CLASSROOM_SELECT = """
    SELECT c.id, c.name, c.subject, c.subject_area, c.grade_group, c.teacher_id, c.created_at,
           c.invite_code, p.full_name AS teacher_name,
           (SELECT count(*) FROM public.classroom_members m WHERE m.classroom_id = c.id)::int AS student_count
      FROM public.classrooms c
      JOIN public.profiles p ON p.id = c.teacher_id
"""
_TOPIC_COLUMNS = "id, classroom_id, title, kind, scheduled_date, status, position, material_files"


class ClassroomForbidden(Exception):
    """El usuario no es dueño ni miembro del aula (o no tiene el rol requerido)."""


class ClassroomNotFound(Exception):
    """El aula, el tema o el código de invitación no existen."""


class ClassroomRepository(Protocol):
    def get_me(self, user_id: UUID) -> dict[str, Any]: ...
    def update_me(self, user_id: UUID, changes: dict[str, Any]) -> dict[str, Any]: ...
    def list_classrooms(self, user_id: UUID, role: str) -> list[dict[str, Any]]: ...
    def create_classroom(self, teacher_id: UUID, data: dict[str, Any]) -> dict[str, Any]: ...
    def access(self, classroom_id: UUID, user_id: UUID) -> Access | None: ...
    def get_classroom(self, classroom_id: UUID) -> dict[str, Any]: ...
    def update_classroom(self, classroom_id: UUID, changes: dict[str, Any]) -> dict[str, Any]: ...
    def delete_classroom(self, classroom_id: UUID) -> None: ...
    def regenerate_invite_code(self, classroom_id: UUID, teacher_id: UUID) -> str: ...
    def join_classroom(self, code: str, student_id: UUID) -> UUID: ...
    def list_members(self, classroom_id: UUID) -> list[dict[str, Any]]: ...
    def list_topics(self, classroom_id: UUID) -> list[dict[str, Any]]: ...
    def create_topic(self, classroom_id: UUID, data: dict[str, Any]) -> dict[str, Any]: ...
    def update_topic(self, classroom_id: UUID, topic_id: UUID, changes: dict[str, Any]) -> dict[str, Any]: ...
    def delete_topic(self, classroom_id: UUID, topic_id: UUID) -> None: ...
    def topic_classroom(self, topic_id: UUID) -> UUID | None: ...
    def add_material(self, topic_id: UUID, material_file: dict[str, Any], text: str) -> None: ...
    def get_topic_context(self, classroom_id: UUID, topic_id: UUID) -> dict[str, Any] | None: ...


def _set_clause(allowed: tuple[str, ...], changes: dict[str, Any]) -> tuple[sql.Composed, list[Any]]:
    """`col = %s, ...` solo con columnas permitidas. Los valores dict viajan como jsonb."""
    columns = [c for c in allowed if c in changes]
    clause = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in columns)
    values = [Jsonb(changes[c]) if isinstance(changes[c], dict) else changes[c] for c in columns]
    return clause, values


class PostgresClassroomRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    # --- perfil ---------------------------------------------------------------------------------

    def get_me(self, user_id: UUID) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT id, role, full_name, interests, onboarding_completed FROM public.profiles WHERE id = %s",
                (user_id,),
            ).fetchone()
        if row is None:
            raise ClassroomNotFound()
        return row

    def update_me(self, user_id: UUID, changes: dict[str, Any]) -> dict[str, Any]:
        if changes:
            clause, values = _set_clause(_PROFILE_FIELDS, changes)
            with self._pool.connection() as conn:
                conn.execute(
                    sql.SQL("UPDATE public.profiles SET {} WHERE id = %s").format(clause),
                    (*values, user_id),
                )
        return self.get_me(user_id)

    # --- aulas ----------------------------------------------------------------------------------

    def list_classrooms(self, user_id: UUID, role: str) -> list[dict[str, Any]]:
        if role == "teacher":
            query = _CLASSROOM_SELECT + " WHERE c.teacher_id = %s ORDER BY c.created_at"
        else:
            query = (
                _CLASSROOM_SELECT
                + " WHERE c.id IN (SELECT classroom_id FROM public.classroom_members WHERE student_id = %s)"
                + " ORDER BY c.created_at"
            )
        with self._pool.connection() as conn:
            return conn.execute(query, (user_id,)).fetchall()

    def create_classroom(self, teacher_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        with self._pool.connection() as conn:
            # `invite_code` lo genera el trigger `classrooms_set_invite_code`.
            row = conn.execute(
                "INSERT INTO public.classrooms (teacher_id, name, subject, subject_area, grade_group) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (teacher_id, data["name"], data["subject"], data["subject_area"], data["grade_group"]),
            ).fetchone()
        assert row is not None
        return self.get_classroom(row["id"])

    def access(self, classroom_id: UUID, user_id: UUID) -> Access | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT (c.teacher_id = %(u)s) AS is_owner, "
                "EXISTS (SELECT 1 FROM public.classroom_members m "
                "         WHERE m.classroom_id = c.id AND m.student_id = %(u)s) AS is_member "
                "FROM public.classrooms c WHERE c.id = %(c)s",
                {"u": user_id, "c": classroom_id},
            ).fetchone()
        if row is None:
            return None
        if row["is_owner"]:
            return "owner"
        return "member" if row["is_member"] else None

    def get_classroom(self, classroom_id: UUID) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(_CLASSROOM_SELECT + " WHERE c.id = %s", (classroom_id,)).fetchone()
        if row is None:
            raise ClassroomNotFound()
        return row

    def update_classroom(self, classroom_id: UUID, changes: dict[str, Any]) -> dict[str, Any]:
        if changes:
            clause, values = _set_clause(_CLASSROOM_FIELDS, changes)
            with self._pool.connection() as conn:
                conn.execute(
                    sql.SQL("UPDATE public.classrooms SET {} WHERE id = %s").format(clause),
                    (*values, classroom_id),
                )
        return self.get_classroom(classroom_id)

    def delete_classroom(self, classroom_id: UUID) -> None:
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM public.classrooms WHERE id = %s", (classroom_id,))

    def regenerate_invite_code(self, classroom_id: UUID, teacher_id: UUID) -> str:
        try:
            with self._pool.connection() as conn:
                row = conn.execute(
                    "SELECT public.regenerate_invite_code(%s, %s) AS code", (classroom_id, teacher_id)
                ).fetchone()
        except pg_errors.InsufficientPrivilege as exc:  # 42501
            raise ClassroomForbidden() from exc
        assert row is not None
        return str(row["code"])

    def join_classroom(self, code: str, student_id: UUID) -> UUID:
        try:
            with self._pool.connection() as conn:
                row = conn.execute("SELECT public.join_classroom(%s, %s) AS id", (code, student_id)).fetchone()
        except pg_errors.InsufficientPrivilege as exc:  # 42501
            raise ClassroomForbidden() from exc
        except pg_errors.NoDataFound as exc:  # P0002
            raise ClassroomNotFound() from exc
        assert row is not None
        return row["id"]

    def list_members(self, classroom_id: UUID) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT m.student_id, p.full_name, m.joined_at, m.bonus_points "
                "FROM public.classroom_members m JOIN public.profiles p ON p.id = m.student_id "
                "WHERE m.classroom_id = %s ORDER BY p.full_name, m.joined_at",
                (classroom_id,),
            ).fetchall()

    # --- temas ----------------------------------------------------------------------------------

    def list_topics(self, classroom_id: UUID) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            return conn.execute(
                f"SELECT {_TOPIC_COLUMNS} FROM public.syllabus_topics WHERE classroom_id = %s "
                "ORDER BY position, scheduled_date NULLS LAST, title",
                (classroom_id,),
            ).fetchall()

    def create_topic(self, classroom_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        with self._pool.connection() as conn:
            row = conn.execute(
                f"INSERT INTO public.syllabus_topics (classroom_id, title, kind, scheduled_date, position) "
                f"VALUES (%s, %s, %s, %s, "
                f"  (SELECT COALESCE(MAX(position), 0) + 1 FROM public.syllabus_topics WHERE classroom_id = %s)) "
                f"RETURNING {_TOPIC_COLUMNS}",
                (classroom_id, data["title"], data["kind"], data.get("scheduled_date"), classroom_id),
            ).fetchone()
        assert row is not None
        return row

    def update_topic(self, classroom_id: UUID, topic_id: UUID, changes: dict[str, Any]) -> dict[str, Any]:
        with self._pool.connection() as conn:
            if changes:
                clause, values = _set_clause(_TOPIC_FIELDS, changes)
                conn.execute(
                    sql.SQL("UPDATE public.syllabus_topics SET {} WHERE id = %s AND classroom_id = %s").format(clause),
                    (*values, topic_id, classroom_id),
                )
            row = conn.execute(
                f"SELECT {_TOPIC_COLUMNS} FROM public.syllabus_topics WHERE id = %s AND classroom_id = %s",
                (topic_id, classroom_id),
            ).fetchone()
        if row is None:
            raise ClassroomNotFound()
        return row

    def delete_topic(self, classroom_id: UUID, topic_id: UUID) -> None:
        with self._pool.connection() as conn:
            deleted = conn.execute(
                "DELETE FROM public.syllabus_topics WHERE id = %s AND classroom_id = %s RETURNING id",
                (topic_id, classroom_id),
            ).fetchone()
        if deleted is None:
            raise ClassroomNotFound()

    # --- material del docente -------------------------------------------------------------------

    def topic_classroom(self, topic_id: UUID) -> UUID | None:
        with self._pool.connection() as conn:
            row = conn.execute("SELECT classroom_id FROM public.syllabus_topics WHERE id = %s", (topic_id,)).fetchone()
        return None if row is None else row["classroom_id"]

    def add_material(self, topic_id: UUID, material_file: dict[str, Any], text: str) -> None:
        """Añade el archivo a `material_files` y su texto a `material_text` (que nunca sale hacia los alumnos)."""
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE public.syllabus_topics SET "
                "material_files = material_files || %s, "
                "material_text = CASE WHEN material_text = '' THEN %s ELSE material_text || E'\\n\\n' || %s END "
                "WHERE id = %s",
                (Jsonb([material_file]), text, text, topic_id),
            )

    def get_topic_context(self, classroom_id: UUID, topic_id: UUID) -> dict[str, Any] | None:
        """Título y texto del material del tema. Solo para uso interno del backend (p. ej. el prompt de Feyn)."""
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT title, material_text, material_files FROM public.syllabus_topics WHERE id = %s AND classroom_id = %s",
                (topic_id, classroom_id),
            ).fetchone()
