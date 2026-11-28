"""Prueba las consultas SQL contra un PostgreSQL real y vacío.

Se omite si no hay `TEST_DATABASE_URL`. Borra y recrea el esquema `public`, así que SOLO acepta una base local
(socket Unix, localhost o 127.0.0.1): nunca la base de Foundathyon.

    TEST_DATABASE_URL=postgresql://postgres@localhost:5432/postgres pytest tests/test_sql_integration.py
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="Define TEST_DATABASE_URL (Postgres local) para probar el SQL.")

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"


def _is_local(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or parse_qs(parsed.query).get("host", [""])[0]
    return host in ("", "localhost", "127.0.0.1") or host.startswith("/")


@pytest.fixture(scope="module")
def pool():
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    assert _is_local(URL), "TEST_DATABASE_URL debe apuntar a una base local: la prueba borra el esquema public."
    pool = ConnectionPool(URL, min_size=1, max_size=3, kwargs={"row_factory": dict_row}, open=True)
    with pool.connection() as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        core = (MIGRATIONS / "0001_core_schema.sql").read_text()
        # El bloque de buckets usa `storage.buckets`, que solo existe en Supabase.
        conn.execute(core.split("-----------------------------------------------------------\n  -- SECCION DE BUCKETS")[0])
        for name in ("0002_adaptive_engine.sql", "0003_quick_game.sql"):
            conn.execute((MIGRATIONS / name).read_text())
    yield pool
    pool.close()


def _profile(pool, role, name):
    user_id = uuid4()
    with pool.connection() as conn:
        conn.execute("INSERT INTO public.profiles (id, role, full_name) VALUES (%s, %s, %s)", (user_id, role, name))
    return user_id


def test_classrooms_topics_and_materials(pool):
    from app.services.classroom_repository import ClassroomForbidden, ClassroomNotFound, PostgresClassroomRepository

    repo = PostgresClassroomRepository(pool)
    teacher, student, other = _profile(pool, "teacher", "Laura"), _profile(pool, "student", "Ana"), _profile(pool, "teacher", "Otro")

    room = repo.create_classroom(
        teacher, {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    )
    code = room["invite_code"]
    assert len(code) == 6 and room["teacher_name"] == "Laura" and room["student_count"] == 0
    assert repo.access(room["id"], teacher) == "owner" and repo.access(room["id"], student) is None

    assert repo.join_classroom(code.lower(), student) == room["id"]
    assert repo.access(room["id"], student) == "member"
    with pytest.raises(ClassroomNotFound):
        repo.join_classroom("ZZZZZZ", student)
    with pytest.raises(ClassroomForbidden):
        repo.join_classroom(code, teacher)  # un docente no puede unirse como alumno
    assert [m["full_name"] for m in repo.list_members(room["id"])] == ["Ana"]
    assert [c["id"] for c in repo.list_classrooms(student, "student")] == [room["id"]]

    new_code = repo.regenerate_invite_code(room["id"], teacher)
    assert new_code != code
    with pytest.raises(ClassroomForbidden):
        repo.regenerate_invite_code(room["id"], other)

    first = repo.create_topic(room["id"], {"title": "Fracciones", "kind": "cycle", "scheduled_date": "2026-03-10"})
    second = repo.create_topic(room["id"], {"title": "Decimales", "kind": "cycle"})
    assert (first["position"], second["position"]) == (1, 2) and second["scheduled_date"] is None
    changed = repo.update_topic(room["id"], first["id"], {"status": "taught", "scheduled_date": None})
    assert changed["status"] == "taught" and changed["scheduled_date"] is None

    repo.add_material(first["id"], {"id": str(uuid4()), "filename": "a.pdf", "chars": 5}, "Hola")
    repo.add_material(first["id"], {"id": str(uuid4()), "filename": "b.pdf", "chars": 5}, "Mundo")
    ctx = repo.get_topic_context(room["id"], first["id"])
    assert ctx is not None and ctx["material_text"] == "Hola\n\nMundo" and len(ctx["material_files"]) == 2
    assert "material_text" not in repo.list_topics(room["id"])[0]
    assert repo.topic_classroom(first["id"]) == room["id"]

    me = repo.update_me(student, {"interests": {"likes": ["Minecraft"]}, "onboarding_completed": True})
    assert me["interests"] == {"likes": ["Minecraft"]} and me["onboarding_completed"] is True

    repo.delete_topic(room["id"], second["id"])
    with pytest.raises(ClassroomNotFound):
        repo.delete_topic(room["id"], second["id"])
    repo.delete_classroom(room["id"])
    assert repo.access(room["id"], teacher) is None


def test_quick_game_leaderboard_and_bonus(pool):
    from app.services import quick_game_service as qg
    from app.services.classroom_repository import PostgresClassroomRepository
    from app.services.games_repository import PostgresGamesRepository

    classrooms, games = PostgresClassroomRepository(pool), PostgresGamesRepository(pool)
    teacher = _profile(pool, "teacher", "Laura")
    ana, beto = _profile(pool, "student", "Ana López"), _profile(pool, "student", "Beto Núñez")
    room = classrooms.create_classroom(
        teacher, {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    )
    for student in (ana, beto):
        classrooms.join_classroom(room["invite_code"], student)
    topic = classrooms.create_topic(room["id"], {"title": "Fracciones", "kind": "cycle"})
    prereq = classrooms.create_topic(room["id"], {"title": "Sumas", "kind": "prerequisite"})
    classrooms.add_material(topic["id"], {"id": str(uuid4())}, "El denominador indica las partes.")
    classrooms.add_material(prereq["id"], {"id": str(uuid4())}, "Sumar es juntar.")
    sources = games.topic_sources(room["id"])
    assert [s.title for s in sources] == ["Fracciones"]  # solo temas del ciclo con material

    questions = qg.build_questions(6, [], None)
    game_id, created = games.create_game(room["id"], ana, qg.QUICK_GAME_SECONDS, questions)
    game = games.get_game(game_id)
    assert game is not None and game.questions == questions and game.answers == [] and game.created_at == created

    first = {"question_id": questions[0]["id"], "choice_index": questions[0]["correct_index"], "response_ms": 1200, "at": created.isoformat()}
    assert games.append_answer(game_id, 0, first) is True
    assert games.append_answer(game_id, 0, first) is False  # otra escritura ya ocupó ese lugar
    second = {**first, "question_id": questions[1]["id"], "choice_index": questions[1]["correct_index"]}
    assert games.append_answer(game_id, 1, second) is True

    game = games.get_game(game_id)
    assert game is not None
    points, correct, total = qg.tally(game.questions, game.answers)
    assert (correct, total) == (2, 2) and points > 0
    assert games.finalize_game(game, points, correct, total, 3000, []) is True
    assert games.finalize_game(game, points, correct, total, 3000, []) is False  # idempotente
    assert games.append_answer(game_id, 2, first) is False  # cerrada
    saved = games.saved_score(game_id, ana)
    assert saved is not None and (saved.points, saved.correct, saved.total) == (points, 2, 2)

    board = games.leaderboard(room["id"])
    assert [(r["full_name"], r["points"]) for r in board] == [("Ana López", points), ("Beto Núñez", 0)]

    assert games.grant_bonus(room["id"], beto, teacher, 20, "Participación") == (20, 20)
    assert games.grant_bonus(room["id"], beto, teacher, 40, "Ayudó") == (60, 60)
    assert games.grant_bonus(room["id"], ana, teacher, 10, "Bien") == (10, 10 + points)
    assert games.grant_bonus(room["id"], uuid4(), teacher, 10, "Nadie") is None
    board = games.leaderboard(room["id"])
    expected = sorted([("Ana López", points + 10), ("Beto Núñez", 60)], key=lambda row: (-row[1], row[0]))
    assert [(r["full_name"], r["points"]) for r in board] == expected
    with pool.connection() as conn:
        events = conn.execute("SELECT count(*) AS n FROM public.bonus_point_events WHERE classroom_id = %s", (room["id"],)).fetchone()
    assert events is not None and events["n"] == 3


def _count(pool, query, *params):
    with pool.connection() as conn:
        row = conn.execute(query, params).fetchone()
    assert row is not None
    return row["n"]


def _classroom_with_students(pool, count):
    from app.services.classroom_repository import PostgresClassroomRepository

    repo = PostgresClassroomRepository(pool)
    teacher = _profile(pool, "teacher", "Laura")
    students = [_profile(pool, "student", f"Alumno {i}") for i in range(count)]
    room = repo.create_classroom(
        teacher, {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    )
    for student in students:
        repo.join_classroom(room["invite_code"], student)
    topic = repo.create_topic(room["id"], {"title": "Fracciones", "kind": "cycle"})
    repo.update_topic(room["id"], topic["id"], {"status": "taught"})
    return repo, teacher, students, room["id"], topic["id"]


def test_feyn_events_activity_and_automatic_review(pool):
    from app.services.events_repository import PostgresEventsRepository

    repo, _, students, room, topic = _classroom_with_students(pool, 4)
    events = PostgresEventsRepository(pool)

    events.record_activity(students[0])
    events.record_activity(students[0])  # un día cuenta una sola vez
    assert _count(pool, "SELECT count(*) AS n FROM public.activity_days WHERE student_id = %s", students[0]) == 1

    events.record_feyn_result(students[0], room, topic, 40.0, ["denominador"])
    with pool.connection() as conn:
        session = conn.execute("SELECT coverage::float AS c, mastered, struggles FROM public.feyn_sessions WHERE student_id = %s", (students[0],)).fetchone()
    assert session == {"c": 0.4, "mastered": False, "struggles": ["denominador"]}
    events.record_feyn_result(students[0], room, topic, 90.0, [])
    with pool.connection() as conn:
        session = conn.execute("SELECT coverage::float AS c, mastered, struggles FROM public.feyn_sessions WHERE student_id = %s", (students[0],)).fetchone()
    assert session == {"c": 0.9, "mastered": True, "struggles": []}
    assert _count(pool, "SELECT count(*) AS n FROM public.feyn_sessions WHERE student_id = %s", students[0]) == 1
    assert _count(pool, "SELECT count(*) AS n FROM public.topic_score_events WHERE student_id = %s", students[0]) == 2

    # Con solo 2 de 4 alumnos con puntaje no se decide nada; con 3 por debajo de 60 % el tema pasa a repasar.
    def status():
        return repo.list_topics(room)[0]["status"]

    events.record_feyn_result(students[1], room, topic, 30.0, ["x"])
    assert status() == "taught"
    events.record_feyn_result(students[2], room, topic, 20.0, ["x"])
    events.record_feyn_result(students[0], room, topic, 10.0, ["x"])  # su último puntaje cuenta, no el mejor
    assert status() == "review"
    for student in students[:3]:
        events.record_feyn_result(student, room, topic, 100.0, [])
    assert status() == "review"  # no regresa solo a "impartido"


def test_quick_game_registers_topic_quiz_scores_and_activity(pool):
    from app.services import quick_game_service as qg
    from app.services.games_repository import PostgresGamesRepository

    repo, _, students, room, topic = _classroom_with_students(pool, 1)
    games = PostgresGamesRepository(pool)
    questions = qg.build_questions(4, [], None)
    questions[0].update(source="class_topic", topic_id=str(topic))
    game_id, created = games.create_game(room, students[0], qg.QUICK_GAME_SECONDS, questions)
    answers = [{"question_id": questions[0]["id"], "choice_index": questions[0]["correct_index"], "response_ms": 900, "at": created.isoformat()}]
    assert games.append_answer(game_id, 0, answers[0])
    game = games.get_game(game_id)
    assert game is not None
    scores = [(UUID_(t), s) for t, s in qg.topic_scores(game.questions, game.answers)]
    assert scores == [(topic, 100.0)]
    assert games.finalize_game(game, 150, 1, 1, 900, scores)
    with pool.connection() as conn:
        event = conn.execute("SELECT score::float AS s, source FROM public.topic_score_events WHERE student_id = %s", (students[0],)).fetchone()
    assert event == {"s": 100.0, "source": "quiz"}
    assert _count(pool, "SELECT count(*) AS n FROM public.activity_days WHERE student_id = %s", students[0]) == 1


def UUID_(value):
    from uuid import UUID

    return UUID(value)


def test_adaptive_attempt_counts_as_activity(pool):
    from app.services.adaptive_repository import AttemptRecord, PostgresAdaptiveRepository

    student = _profile(pool, "student", "Ana")
    PostgresAdaptiveRepository(pool).insert_attempt(
        AttemptRecord(student, "sudoku", "MATH", "MATH_EMPLOY", "facil", True, 0.0, 0.8, False, 0.0, 0.1, {}, {}, [])
    )
    assert _count(pool, "SELECT count(*) AS n FROM public.activity_days WHERE student_id = %s", student) == 1


def test_reports_from_real_events(pool):
    from datetime import UTC, datetime, timedelta

    from app.services import report_service as rs
    from app.services.reports_repository import PostgresReportsRepository

    repo, teacher, students, room, topic = _classroom_with_students(pool, 2)
    reports = PostgresReportsRepository(pool)
    now = datetime.now(UTC)
    with pool.connection() as conn:
        # Historia sintética: 30 días atrás ambos en 40; 10 días atrás suben a 70 y 80.
        for student, before, after in ((students[0], 40, 70), (students[1], 40, 80)):
            conn.execute("INSERT INTO public.topic_score_events (student_id, topic_id, score, source, recorded_at) VALUES (%s, %s, %s, 'quiz', %s)", (student, topic, before, now - timedelta(days=30)))
            conn.execute("INSERT INTO public.topic_score_events (student_id, topic_id, score, source, recorded_at) VALUES (%s, %s, %s, 'quiz', %s)", (student, topic, after, now - timedelta(days=10)))
        conn.execute("INSERT INTO public.activity_days (student_id, day) VALUES (%s, current_date)", (students[0],))
        conn.execute("INSERT INTO public.student_diagnostics (student_id, classroom_id, type, score, invalidated, integrity_events) VALUES (%s, %s, 'prior_knowledge', 55, true, '[{\"t\": 1}]')", (students[1], room))
    assert reports.topic_in_classroom(room, topic) and not reports.topic_in_classroom(room, uuid4())
    strategy_id = reports.add_strategy(room, "Explicación visual", now - timedelta(days=24), topic)
    reports.add_strategy(room, "Sin fecha", None, None)

    data = reports.classroom_data(room)
    assert len(data.members) == 2 and len(data.events) == 4 and data.integrity_flags == 1
    assert data.invalidated == {students[1]: 1} and set(data.last_activity) == {students[0]}
    report = rs.build_classroom_report(room, data, now)
    assert report.overall_avg == 75.0 and report.topics[0].students_below_threshold == 0
    [point] = report.inflection_points  # la estrategia reciente aún no cumple 14 días
    assert point.strategy_id == strategy_id and (point.avg_before, point.avg_after, point.delta) == (40.0, 75.0, 35.0)
    assert [r.reasons for r in report.at_risk_students] == [["Diagnóstico invalidado por cambios de pestaña"]]  # se unió hoy: aún no cuenta como inactivo

    student = reports.student_data(room, students[0])
    assert student is not None and student.member.full_name == "Alumno 0"
    individual = rs.build_student_report(room, student, rank=1, now=now)
    assert individual.topics[0].score == 70.0 and len(individual.topics[0].trend) == 2
    assert reports.student_data(room, uuid4()) is None
