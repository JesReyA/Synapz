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
    assert games.finalize_game(game, points, correct, total, 3000) is True
    assert games.finalize_game(game, points, correct, total, 3000) is False  # idempotente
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
