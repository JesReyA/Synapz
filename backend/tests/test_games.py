import random
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import settings
from app.routers import classrooms, games
from app.schemas.games import TopicQuestion
from app.services import quick_game_service as qg
from app.services.games_repository import GameRow, SavedScore
from tests.test_classrooms_router import FakeClassrooms

MATERIAL = "Una fracción representa partes iguales de un todo. El denominador indica en cuántas partes se divide."


# --- Funciones puras -----------------------------------------------------------------------------


def test_score_matches_the_client_formula():
    assert qg.score_for_answer(0, 1) == 150  # 100 + 50 de velocidad, x1
    assert qg.score_for_answer(2500, 3) == 188  # (100 + 25) x 1.5 = 187.5, la mitad sube
    assert qg.score_for_answer(6000, 1) == 100  # sin bono de velocidad
    assert qg.combo_multiplier(2) == 1 and qg.combo_multiplier(3) == 1.5 and qg.combo_multiplier(40) == 3


def test_tally_resets_combo_on_a_miss():
    questions = [{"id": str(i), "correct_index": 0} for i in range(5)]
    answers = [{"question_id": str(i), "choice_index": c, "response_ms": 6000} for i, c in enumerate([0, 0, 1, 0, 0])]
    # 100 + 100 + (fallo) + 100 + 100: nunca se llega al tercer acierto seguido.
    assert qg.tally(questions, answers) == (400, 4, 5)


def test_effective_response_cannot_be_faster_than_real_time():
    assert qg.effective_response_ms(10, 100) == qg.MIN_RESPONSE_MS
    assert qg.effective_response_ms(10, 9000) == 9000 - qg.LATENCY_SLACK_MS
    assert qg.effective_response_ms(4000, 4500) == 4000


@pytest.mark.parametrize(
    ("full", "short"),
    [("Valeria Montes Díaz", "Valeria M."), ("  ana   lópez ", "ana L."), ("Mateo", "Mateo"), ("", "Alumno")],
)
def test_abbreviate_name(full, short):
    assert qg.abbreviate_name(full) == short


def test_topic_questions_keep_only_grounded_and_distinct():
    good = TopicQuestion(prompt="¿Qué indica el denominador?", correct="Las partes", wrong="El total", quote=MATERIAL[:40])
    fake_quote = good.model_copy(update={"quote": "algo que el material no dice"})
    same = good.model_copy(update={"wrong": "las partes"})
    kept = qg.valid_topic_questions([good, fake_quote, same], MATERIAL)
    assert [q.prompt for q in kept] == ["¿Qué indica el denominador?"]


def test_build_questions_mixes_topic_and_basic_and_hides_answers():
    source = qg.TopicSource(str(uuid4()), "Fracciones", MATERIAL)
    qs = [TopicQuestion(prompt=f"P{i}", correct=f"c{i}", wrong=f"w{i}", quote=MATERIAL[:30]) for i in range(6)]
    questions = qg.build_questions(20, [source], lambda t, m, n: qs, random.Random(7))
    assert len(questions) == 20
    assert sum(q["source"] == "class_topic" for q in questions) == 5
    assert all(q["options"][q["correct_index"]] for q in questions)
    assert "correct_index" not in qg.public_question(questions[0])


def test_build_questions_falls_back_to_basic_when_ai_fails():
    def boom(*_args):
        raise RuntimeError("Gemini caído")

    source = qg.TopicSource(str(uuid4()), "Fracciones sin cache", MATERIAL + " extra")
    questions = qg.build_questions(8, [source], boom, random.Random(1))
    assert len(questions) == 8 and {q["source"] for q in questions} == {"basic_operation"}


# --- Router con repositorios en memoria ------------------------------------------------------------


class _Clock(datetime):
    """`datetime` con la hora controlada por el test."""

    current = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)

    @classmethod
    def now(cls, tz=None):
        return cls.current


class FakeGames:
    def __init__(self, rooms: FakeClassrooms) -> None:
        self.rooms = rooms
        self.games: dict = {}
        self.scores: dict = {}
        self.bonus: dict = {}

    def topic_sources(self, classroom_id):
        return [
            qg.TopicSource(str(t["id"]), t["title"], t["material_text"])
            for t in self.rooms.topics.values()
            if t["classroom_id"] == classroom_id and t["kind"] == "cycle" and t.get("material_text")
        ]

    def create_game(self, classroom_id, student_id, duration_seconds, questions):
        game_id = uuid4()
        self.games[game_id] = GameRow(game_id, classroom_id, student_id, duration_seconds, questions, [], _Clock.current, None)
        return game_id, _Clock.current

    def get_game(self, game_id):
        return self.games.get(game_id)

    def append_answer(self, game_id, expected_len, answer):
        game = self.games[game_id]
        if game.submitted_at is not None or len(game.answers) != expected_len:
            return False
        game.answers.append(answer)
        return True

    def finalize_game(self, game, points, correct, total, duration_ms, topic_scores):
        current = self.games[game.id]
        if current.submitted_at is not None:
            return False
        self.games[game.id] = _closed(current)
        self.scores[(game.student_id, game.id)] = (game.classroom_id, points, correct, total)
        self.topic_scores = getattr(self, "topic_scores", []) + list(topic_scores)
        return True

    def saved_score(self, game_id, student_id):
        row = next((v for (s, g), v in self.scores.items() if s == student_id and g == game_id), None)
        return None if row is None else SavedScore(row[1], row[2], row[3])

    def leaderboard(self, classroom_id):
        rows = []
        for student_id in self.rooms.members.get(classroom_id, ()):
            played = sum(v[1] for (s, _), v in self.scores.items() if s == student_id and v[0] == classroom_id)
            rows.append(
                {
                    "student_id": student_id,
                    "full_name": self.rooms.get_me(student_id)["full_name"],
                    "points": played + self.bonus.get((classroom_id, student_id), 0),
                }
            )
        return sorted(rows, key=lambda r: (-r["points"], r["full_name"], str(r["student_id"])))

    def grant_bonus(self, classroom_id, student_id, teacher_id, points, reason):
        if student_id not in self.rooms.members.get(classroom_id, ()):
            return None
        key = (classroom_id, student_id)
        self.bonus[key] = self.bonus.get(key, 0) + points
        played = sum(v[1] for (s, _), v in self.scores.items() if s == student_id and v[0] == classroom_id)
        return self.bonus[key], self.bonus[key] + played


def _closed(game: GameRow) -> GameRow:
    return GameRow(
        game.id, game.classroom_id, game.student_id, game.duration_seconds, game.questions, game.answers,
        game.created_at, _Clock.current,
    )


@pytest.fixture(scope="module")
def app_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def world(profiles, app_key, monkeypatch):
    rooms = FakeClassrooms(profiles)
    fake_games = FakeGames(rooms)
    _Clock.current = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    monkeypatch.setattr(games, "datetime", _Clock)
    monkeypatch.setattr(security, "_signing_key", lambda token: app_key.public_key())
    monkeypatch.setattr(games.gemini_service, "generate_topic_questions", lambda t, m, n: [])
    app = FastAPI()
    app.include_router(games.router)
    app.include_router(games.bonus_router)
    app.dependency_overrides[classrooms.get_classroom_repository] = lambda: rooms
    app.dependency_overrides[games.get_games_repository] = lambda: fake_games
    app.dependency_overrides[security.get_profile_store] = lambda: profiles
    return TestClient(app), rooms, fake_games


@pytest.fixture
def user(profiles, app_key):
    def make(role="student", name=""):
        user_id = uuid4()
        if role != "student":
            profiles.roles[user_id] = role
        token = jwt.encode(
            {"sub": str(user_id), "exp": int(time.time()) + 600, "iss": settings.FOUNDATHYON_ISSUER,
             "aud": settings.FOUNDATHYON_APP_ID},
            app_key, algorithm="RS256", headers={"typ": "at+jwt"},
        )
        return user_id, {"Authorization": f"Bearer {token}"}, name

    return make


def _classroom(rooms, teacher_id, *students):
    room = rooms.create_classroom(
        teacher_id, {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    )
    for student_id, _, name in students:
        rooms.members.setdefault(room["id"], set()).add(student_id)
        rooms.update_me(student_id, {"full_name": name})
    return room["id"]


def _start(client, room, headers, count=8):
    res = client.get("/api/math/quick-game", params={"classroom_id": str(room), "count": count}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def _answer_all(client, world_games, started, headers, choose_correct=True):
    game = world_games.games[next(g for g in world_games.games if str(g) == started["game_id"])]
    out = []
    for question in started["questions"]:
        stored = next(q for q in game.questions if q["id"] == question["id"])
        choice = stored["correct_index"] if choose_correct else 1 - stored["correct_index"]
        _Clock.current += timedelta(seconds=3)
        res = client.post(
            f"/api/math/quick-game/{started['game_id']}/answer",
            json={"question_id": question["id"], "choice_index": choice, "response_ms": 2500},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        out.append(res.json()["correct"])
    return out


def test_quick_game_never_exposes_answers_and_scores_on_the_server(world, user):
    client, rooms, fake_games = world
    teacher, student = user("teacher"), user(name="Valeria Montes")
    room = _classroom(rooms, teacher[0], student)
    started = _start(client, room, student[1], count=8)
    assert started["duration_seconds"] == qg.QUICK_GAME_SECONDS and len(started["questions"]) == 8
    assert all("correct_index" not in q and len(q["options"]) == 2 for q in started["questions"])

    assert _answer_all(client, fake_games, started, student[1]) == [True] * 8
    res = client.post("/api/math/quick-game/submit", json={"game_id": started["game_id"]}, headers=student[1])
    assert res.status_code == 200
    body = res.json()
    # Las respuestas llegaron cada 3 s reales: el bono de velocidad usa 2500 ms declarados.
    expected = sum(qg.score_for_answer(max(2500, 3000 - qg.LATENCY_SLACK_MS), c) for c in range(1, 9))
    assert body == {"points": expected, "correct": 8, "total": 8, "rank": 1}

    # Cerrar otra vez devuelve el mismo puntaje y no lo duplica.
    again = client.post("/api/math/quick-game/submit", json={"game_id": started["game_id"]}, headers=student[1])
    assert again.json() == body
    assert len(fake_games.scores) == 1


def test_answer_rules(world, user):
    client, rooms, fake_games = world
    teacher, student, other = user("teacher"), user(), user()
    room = _classroom(rooms, teacher[0], student, other)
    started = _start(client, room, student[1], count=4)
    url = f"/api/math/quick-game/{started['game_id']}/answer"
    first = started["questions"][0]["id"]
    body = {"question_id": first, "choice_index": 0, "response_ms": 3000}

    assert client.post(url, json=body, headers=other[1]).status_code == 404  # partida de otro alumno
    assert client.post(url, json={**body, "question_id": "no-existe"}, headers=student[1]).status_code == 422
    assert client.post(url, json=body, headers=student[1]).status_code == 200
    again = client.post(url, json=body, headers=student[1])
    assert again.status_code == 422 and "Ya respondiste" in again.json()["detail"]["message"]
    _Clock.current += timedelta(seconds=qg.QUICK_GAME_SECONDS + qg.END_GRACE_SECONDS + 1)
    late = {**body, "question_id": started["questions"][1]["id"]}
    assert client.post(url, json=late, headers=student[1]).status_code == 422


def test_cheater_claiming_zero_ms_gets_no_extra_speed_bonus(world, user):
    client, rooms, fake_games = world
    teacher, student = user("teacher"), user()
    room = _classroom(rooms, teacher[0], student)
    started = _start(client, room, student[1], count=2)
    game = fake_games.games[next(iter(fake_games.games))]
    _Clock.current += timedelta(seconds=9)
    q = started["questions"][0]["id"]
    client.post(
        f"/api/math/quick-game/{started['game_id']}/answer",
        json={"question_id": q, "choice_index": 0, "response_ms": 0},
        headers=student[1],
    )
    assert game.answers[0]["response_ms"] == 9000 - qg.LATENCY_SLACK_MS


def test_game_requires_membership_and_student_role(world, user):
    client, rooms, _ = world
    teacher, member, outsider = user("teacher"), user(), user()
    room = _classroom(rooms, teacher[0], member)
    params = {"classroom_id": str(room)}
    assert client.get("/api/math/quick-game", params=params, headers=outsider[1]).status_code == 403
    assert client.get("/api/math/quick-game", params=params, headers=teacher[1]).status_code == 403
    assert client.get("/api/math/quick-game", params=params).status_code == 401
    assert client.get("/api/math/quick-game", params={**params, "count": 99}, headers=member[1]).status_code == 422


def test_topic_questions_come_from_teacher_material(world, user, monkeypatch):
    client, rooms, _ = world
    teacher, student = user("teacher"), user()
    room = _classroom(rooms, teacher[0], student)
    topic = rooms.create_topic(room, {"title": "Fracciones tema", "kind": "cycle"})
    rooms.add_material(topic["id"], {"id": str(uuid4())}, MATERIAL)
    pool = [TopicQuestion(prompt=f"¿Pregunta {i}?", correct=f"ok{i}", wrong=f"mal{i}", quote=MATERIAL[:35]) for i in range(5)]
    monkeypatch.setattr(games.gemini_service, "generate_topic_questions", lambda t, m, n: pool)
    started = _start(client, room, student[1], count=8)
    assert sum(q["source"] == "class_topic" for q in started["questions"]) == 2


def test_leaderboard_names_order_and_visibility(world, user):
    client, rooms, fake_games = world
    teacher, ana, beto, outsider = user("teacher"), user(name="Ana López Ruiz"), user(name="Beto Núñez"), user()
    room = _classroom(rooms, teacher[0], ana, beto)

    def play(who):
        started = _start(client, room, who[1], count=4)
        _answer_all(client, fake_games, started, who[1])
        client.post("/api/math/quick-game/submit", json={"game_id": started["game_id"]}, headers=who[1])

    play(ana)
    board = client.get("/api/math/leaderboard", params={"classroom_id": str(room)}, headers=beto[1]).json()
    assert [e["name"] for e in board["entries"]] == ["Ana L.", "Beto N."]
    assert [e["is_me"] for e in board["entries"]] == [False, True]
    assert board["entries"][0]["points"] > 0 == board["entries"][1]["points"]

    as_teacher = client.get("/api/math/leaderboard", params={"classroom_id": str(room)}, headers=teacher[1]).json()
    assert not any(e["is_me"] for e in as_teacher["entries"])
    assert client.get("/api/math/leaderboard", params={"classroom_id": str(room)}, headers=outsider[1]).status_code == 403
    other_teacher = user("teacher")
    assert client.get("/api/math/leaderboard", params={"classroom_id": str(room)}, headers=other_teacher[1]).status_code == 403


def test_bonus_points_change_the_ranking(world, user):
    client, rooms, _ = world
    teacher, ana, beto = user("teacher"), user(name="Ana López"), user(name="Beto Núñez")
    room = _classroom(rooms, teacher[0], ana, beto)
    url = f"/api/classrooms/{room}/bonus-points"

    res = client.post(url, json={"student_id": str(beto[0]), "points": 10, "reason": "Participación"}, headers=teacher[1])
    assert res.status_code == 200 and res.json() == {"student_id": str(beto[0]), "bonus_points": 10, "total_points": 10}
    res = client.post(url, json={"student_id": str(beto[0]), "points": 5, "reason": "Ayudó a un compañero"}, headers=teacher[1])
    assert res.json()["bonus_points"] == 15
    board = client.get("/api/math/leaderboard", params={"classroom_id": str(room)}, headers=ana[1]).json()
    assert [(e["name"], e["points"]) for e in board["entries"]] == [("Beto N.", 15), ("Ana L.", 0)]


def test_bonus_points_validation_and_permissions(world, user):
    client, rooms, _ = world
    teacher, other_teacher, student, stranger = user("teacher"), user("teacher"), user(), user()
    room = _classroom(rooms, teacher[0], student)
    url = f"/api/classrooms/{room}/bonus-points"
    ok = {"student_id": str(student[0]), "points": 10, "reason": "Bien"}

    assert client.post(url, json=ok, headers=student[1]).status_code == 403
    assert client.post(url, json=ok, headers=other_teacher[1]).status_code == 403
    assert client.post(url, json={**ok, "student_id": str(stranger[0])}, headers=teacher[1]).status_code == 404
    for bad in ({"points": 0}, {"points": 51}, {"reason": ""}, {"reason": "x" * 141}):
        assert client.post(url, json={**ok, **bad}, headers=teacher[1]).status_code == 422
    blank = client.post(url, json={**ok, "reason": "   "}, headers=teacher[1])
    assert blank.status_code == 422 and blank.json()["detail"]["code"] == "VALIDATION_ERROR"
