"""Registro de `activity_days` y `topic_score_events` (API_CONTRACT.md §1). De ellos salen las rachas y los reportes.

Son funciones de una sola consulta que reciben la conexión abierta, para que cada repositorio las ejecute dentro de su
propia transacción. No tienen estado ni autorizan nada: el router ya comprobó quién es el alumno y su aula.
"""
from typing import Any
from uuid import UUID

# Un tema "impartido" pasa a "a repasar" cuando el promedio del grupo queda bajo este umbral (requisito A4 CA3).
REVIEW_THRESHOLD = 60.0
# Mínimo de alumnos con puntaje para decidirlo, o todos los del aula si son menos.
REVIEW_MIN_STUDENTS = 3

SCORE_SOURCES = ("diagnostic", "reading", "quiz", "feyn", "lesson")


def record_activity(conn: Any, student_id: UUID) -> None:
    """Marca el día de hoy como activo. Un día cuenta una sola vez."""
    conn.execute(
        "INSERT INTO public.activity_days (student_id) VALUES (%s) ON CONFLICT DO NOTHING",
        (student_id,),
    )


def record_topic_score(conn: Any, student_id: UUID, topic_id: UUID, score: float, source: str) -> None:
    """Guarda un puntaje de 0 a 100 y revisa si el tema debe pasar a "a repasar"."""
    if source not in SCORE_SOURCES:
        raise ValueError(f"Fuente de puntaje desconocida: {source}")
    conn.execute(
        "INSERT INTO public.topic_score_events (student_id, topic_id, score, source) VALUES (%s, %s, %s, %s)",
        (student_id, topic_id, max(0.0, min(100.0, score)), source),
    )
    flag_for_review(conn, topic_id)


def flag_for_review(conn: Any, topic_id: UUID) -> None:
    """Pasa un tema `taught` a `review` si el promedio del último puntaje de cada alumno es menor al umbral.

    Solo baja el estado: si el grupo mejora, el docente decide cuándo lo marca otra vez como impartido.
    """
    conn.execute(
        "WITH latest AS ("
        "  SELECT DISTINCT ON (e.student_id) e.score "
        "    FROM public.topic_score_events e "
        "    JOIN public.syllabus_topics t ON t.id = e.topic_id "
        "    JOIN public.classroom_members m ON m.classroom_id = t.classroom_id AND m.student_id = e.student_id "
        "   WHERE e.topic_id = %(topic)s "
        "   ORDER BY e.student_id, e.recorded_at DESC), "
        "stats AS (SELECT count(*) AS n, avg(score) AS mean FROM latest), "
        "roster AS (SELECT count(*) AS n FROM public.classroom_members "
        "            WHERE classroom_id = (SELECT classroom_id FROM public.syllabus_topics WHERE id = %(topic)s)) "
        "UPDATE public.syllabus_topics SET status = 'review' "
        " WHERE id = %(topic)s AND status = 'taught' "
        "   AND (SELECT n FROM stats) >= LEAST(%(min)s, (SELECT n FROM roster)) "
        "   AND (SELECT n FROM stats) > 0 "
        "   AND (SELECT mean FROM stats) < %(threshold)s",
        {"topic": topic_id, "min": REVIEW_MIN_STUDENTS, "threshold": REVIEW_THRESHOLD},
    )
