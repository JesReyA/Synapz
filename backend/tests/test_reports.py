import time
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import settings
from app.routers import classrooms, games, reports
from app.services import report_service as rs
from tests.test_classrooms_router import FakeClassrooms
from tests.test_games import FakeGames

NOW = datetime(2026, 5, 20, 12, 0, tzinfo=UTC)


def day(offset: int, hour: int = 10) -> datetime:
    """Fecha relativa a `NOW`: day(-30) es 30 días antes."""
    return (NOW + timedelta(days=offset)).replace(hour=hour)


def member(name: str, joined: int = -60) -> rs.Member:
    return rs.Member(uuid4(), name, day(joined))


def topic(title: str, kind: str = "cycle", status: str = "taught") -> rs.TopicInfo:
    return rs.TopicInfo(uuid4(), title, kind, status)


def event(student: rs.Member, t: rs.TopicInfo, score: float, offset: int) -> rs.ScoreEvent:
    return rs.ScoreEvent(student.student_id, t.topic_id, score, day(offset))


def data(members, topics, events, **extra) -> rs.ClassroomData:
    defaults = {
        "last_activity": {m.student_id: NOW.date() for m in members},
        "invalidated": {},
        "integrity_flags": 0,
        "strategies": [],
    }
    return rs.ClassroomData(members=members, topics=topics, events=events, **{**defaults, **extra})


# --- Series y puntos de inflexión ----------------------------------------------------------------


def test_average_series_uses_latest_score_of_each_student():
    a, b, frac = member("Ana"), member("Beto"), topic("Fracciones")
    events = [event(a, frac, 40, -10), event(b, frac, 80, -10), event(a, frac, 60, -5)]
    series = rs.average_series(events)
    assert [(d, v) for d, v in series] == [(day(-10).date(), 60.0), (day(-5).date(), 70.0)]
    assert rs.value_as_of(series, day(-7).date()) == 60.0
    assert rs.value_as_of(series, day(-11).date()) is None


def test_topic_performance_counts_students_below_threshold():
    a, b, c, frac = member("Ana"), member("Beto"), member("Caro"), topic("Fracciones")
    events = [event(a, frac, 30, -9), event(a, frac, 55, -3), event(b, frac, 90, -3), event(c, frac, 70, -2)]
    [perf] = rs.topic_performances(data([a, b, c], [frac, topic("Sin datos")], events))
    assert perf.avg_score == 71.7  # (55 + 90 + 70) / 3
    assert perf.students_below_threshold == 1
    assert [p.avg_score for p in perf.trend] == [30.0, 72.5, 71.7]


def strategy(applied: int, topic_id=None) -> rs.StrategyInfo:
    return rs.StrategyInfo(uuid4(), "Explicación visual con Minecraft", day(applied), topic_id)


def test_inflection_point_needs_ten_points_and_fourteen_days():
    a, frac = member("Ana"), topic("Fracciones")
    events = [event(a, frac, 40, -30), event(a, frac, 65, -12)]
    points = rs.inflection_points(events, [strategy(-20, frac.topic_id)], NOW)
    assert len(points) == 1
    p = points[0]
    assert (p.avg_before, p.avg_after, p.delta) == (40.0, 65.0, 25.0) and p.topic_id == frac.topic_id

    assert rs.inflection_points(events, [strategy(-10, frac.topic_id)], NOW) == []  # aún no pasan 14 días
    small = [event(a, frac, 40, -30), event(a, frac, 47, -12)]
    assert rs.inflection_points(small, [strategy(-20, frac.topic_id)], NOW) == []  # cambio menor a 10 puntos
    assert rs.inflection_points(events, [strategy(-40, frac.topic_id)], NOW) == []  # sin datos antes de la estrategia


def test_strategy_without_topic_measures_the_whole_classroom():
    a, frac, dec = member("Ana"), topic("Fracciones"), topic("Decimales")
    events = [event(a, frac, 40, -30), event(a, dec, 60, -30), event(a, frac, 70, -12), event(a, dec, 80, -12)]
    [point] = rs.inflection_points(events, [strategy(-20)], NOW)
    assert (point.avg_before, point.avg_after) == (50.0, 75.0) and point.topic_id is None


# --- Riesgo y recomendaciones --------------------------------------------------------------------


def test_at_risk_reasons():
    ana, beto, caro, nuevo = member("Ana"), member("Beto"), member("Caro"), member("Nuevo", joined=-2)
    dec, prev = topic("Decimales"), topic("Suma con llevadas", kind="prerequisite")
    events = [event(ana, dec, 45, -3), event(ana, prev, 50, -3), event(beto, dec, 90, -3), event(caro, dec, 85, -3)]
    risk = {
        r.full_name: r.reasons
        for r in rs.at_risk_students(
            data(
                [ana, beto, caro, nuevo],
                [dec, prev],
                events,
                last_activity={ana.student_id: NOW.date(), beto.student_id: day(-9).date(), caro.student_id: NOW.date()},
                invalidated={caro.student_id: 1},
            ),
            NOW,
        )
    }
    assert risk["Ana"] == ["Menos de 60 % en Decimales", "Rezago en Suma con llevadas"]  # del puntaje más bajo al más alto
    assert risk["Beto"] == ["Sin actividad en los últimos 7 días"]
    assert risk["Caro"] == ["Diagnóstico invalidado por cambios de pestaña"]
    assert "Nuevo" not in risk  # se unió hace 2 días: todavía no cuenta como inactivo


def test_recommendations_split_cycle_topics_and_prerequisites():
    a, b, dec, prev, ok = member("Ana"), member("Beto"), topic("Decimales"), topic("Sumas", "prerequisite"), topic("Áreas")
    events = [event(a, dec, 40, -2), event(b, dec, 50, -2), event(a, prev, 30, -2), event(a, ok, 90, -2)]
    perfs = rs.topic_performances(data([a, b], [dec, prev, ok], events))
    texts = [r.text for r in rs.recommendations(perfs, [dec, prev, ok])]
    assert len(texts) == 2 and texts[0].startswith("Asigna nivelación de «Sumas»")
    assert "Repasa «Decimales»" in texts[1] and "2 alumnos están por debajo de 60 %" in texts[1]


def test_classroom_report_reference_and_ordering():
    a, frac, dec, area = member("Ana"), topic("Fracciones"), topic("Decimales"), topic("Áreas")
    events = [event(a, frac, 40, -5), event(a, dec, 70, -5), event(a, area, 95, -5)]
    report = rs.build_classroom_report(uuid4(), data([a], [frac, dec, area], events, integrity_flags=2), NOW)
    assert report.overall_avg == 68.3 and report.integrity_flags == 2 and report.student_count == 1
    assert [t.title for t in report.hardest_topics] == ["Fracciones", "Decimales", "Áreas"]
    assert [t.title for t in report.easiest_topics] == ["Áreas", "Decimales", "Fracciones"]
    assert report.reference.group_level.level == 4 and report.reference.target_min_score == 60


def test_overview_numbers_without_data_has_no_average():
    a = member("Ana")
    assert rs.overview_numbers(data([a], [topic("Fracciones", status="review")], []), NOW) == (None, 0, 1)


# --- Reporte individual --------------------------------------------------------------------------


def test_student_report_summary():
    ana, frac, prev = member("Ana López"), topic("Fracciones"), topic("Sumas", "prerequisite")
    student = rs.StudentData(
        member=ana,
        interests={"likes": ["Minecraft", "Música"], "hobbies": ["Dibujar", "Minecraft"]},
        topics=[frac, prev],
        events=[event(ana, frac, 50, -9), event(ana, frac, 55, -9), event(ana, frac, 72, -2), event(ana, prev, 40, -2)],
        diagnostics=[
            {"type": "mental_math", "score": 80, "invalidated": True},
            {"type": "mental_math", "score": 66, "invalidated": False},
            {"type": "prior_knowledge", "score": 58, "invalidated": False},
        ],
        reading_audio_scores=[80, None, 90],
        feyn_sessions=[
            {"topic_id": frac.topic_id, "mastered": True, "struggles": ["Denominador ", "numerador"]},
            {"topic_id": prev.topic_id, "mastered": False, "struggles": ["denominador"]},
        ],
        games=3,
        best_points=1500,
    )
    report = rs.build_student_report(uuid4(), student, rank=2, now=NOW)
    assert report.interests_summary == ["Minecraft", "Música", "Dibujar"]
    assert [(t.title, t.score, len(t.trend)) for t in report.topics] == [("Fracciones", 72.0, 2), ("Sumas", 40.0, 1)]
    assert report.diagnostics.mental_math_score == 66 and report.diagnostics.prior_knowledge_score == 58
    assert report.diagnostics.invalidated_attempts == 1 and [g.title for g in report.diagnostics.gaps] == ["Sumas"]
    assert (report.reading.sessions, report.reading.avg_audio_score, report.reading.best_audio_score) == (3, 85.0, 90.0)
    assert report.feyn.mastered_topics == ["Fracciones"] and report.feyn.frequent_struggles[0] == "denominador"
    assert (report.quick_game.games, report.quick_game.best_points, report.quick_game.current_rank) == (3, 1500, 2)
    assert report.recommendations[0] == "Nivelar «Sumas» antes de seguir con el temario."


# --- Router con repositorios en memoria ------------------------------------------------------------


class FakeReports:
    def __init__(self, rooms: FakeClassrooms) -> None:
        self.rooms = rooms
        self.events: list[rs.ScoreEvent] = []
        self.strategies: list[rs.StrategyInfo] = []
        self.last_activity: dict[UUID, date] = {}

    def _members(self, classroom_id):
        return [
            rs.Member(s, self.rooms.get_me(s)["full_name"] or "Alumno", day(-60))
            for s in sorted(self.rooms.members.get(classroom_id, ()), key=str)
        ]

    def _topics(self, classroom_id):
        return [
            rs.TopicInfo(t["id"], t["title"], t["kind"], t["status"])
            for t in self.rooms.topics.values()
            if t["classroom_id"] == classroom_id
        ]

    def classroom_data(self, classroom_id):
        topic_ids = {t.topic_id for t in self._topics(classroom_id)}
        members = self._members(classroom_id)
        return rs.ClassroomData(
            members=members,
            topics=self._topics(classroom_id),
            events=[e for e in self.events if e.topic_id in topic_ids],
            last_activity=dict(self.last_activity),
            invalidated={},
            integrity_flags=0,
            strategies=list(self.strategies),
        )

    def student_data(self, classroom_id, student_id):
        found = next((m for m in self._members(classroom_id) if m.student_id == student_id), None)
        if found is None:
            return None
        return rs.StudentData(
            member=found, interests={}, topics=self._topics(classroom_id),
            events=[e for e in self.events if e.student_id == student_id], diagnostics=[],
            reading_audio_scores=[], feyn_sessions=[], games=0, best_points=0,
        )

    def topic_in_classroom(self, classroom_id, topic_id):
        return any(t.topic_id == topic_id for t in self._topics(classroom_id))

    def add_strategy(self, classroom_id, description, applied_at, topic_id):
        strategy_id = uuid4()
        self.strategies.append(rs.StrategyInfo(strategy_id, description, applied_at or datetime.now(UTC), topic_id))
        return strategy_id


@pytest.fixture(scope="module")
def app_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def world(profiles, app_key, monkeypatch):
    rooms = FakeClassrooms(profiles)
    fake_reports = FakeReports(rooms)
    monkeypatch.setattr(security, "_signing_key", lambda token: app_key.public_key())
    app = FastAPI()
    app.include_router(reports.router)
    app.include_router(reports.teacher_router)
    app.dependency_overrides[classrooms.get_classroom_repository] = lambda: rooms
    app.dependency_overrides[reports.get_reports_repository] = lambda: fake_reports
    app.dependency_overrides[games.get_games_repository] = lambda: FakeGames(rooms)
    app.dependency_overrides[security.get_profile_store] = lambda: profiles
    return TestClient(app), rooms, fake_reports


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


def _setup(world, teacher, *students):
    _, rooms, fake = world
    room = rooms.create_classroom(
        teacher[0], {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    )["id"]
    for student_id, _, name in students:
        rooms.members.setdefault(room, set()).add(student_id)
        rooms.update_me(student_id, {"full_name": name})
    topic_row = rooms.create_topic(room, {"title": "Fracciones", "kind": "cycle"})
    topic_row["status"] = "taught"
    return room, topic_row["id"], fake


def test_classroom_report_endpoint(world, user):
    client = world[0]
    teacher, ana, beto = user("teacher"), user(name="Ana López"), user(name="Beto Núñez")
    room, topic_id, fake = _setup(world, teacher, ana, beto)
    fake.events += [
        rs.ScoreEvent(ana[0], topic_id, 40, datetime.now(UTC) - timedelta(days=3)),
        rs.ScoreEvent(beto[0], topic_id, 90, datetime.now(UTC) - timedelta(days=3)),
    ]
    fake.last_activity = {ana[0]: datetime.now(UTC).date(), beto[0]: datetime.now(UTC).date()}
    res = client.get(f"/api/reports/classroom/{room}", headers=teacher[1])
    assert res.status_code == 200
    body = res.json()
    assert body["student_count"] == 2 and body["overall_avg"] == 65.0
    assert body["topics"][0]["students_below_threshold"] == 1
    assert [r["full_name"] for r in body["at_risk_students"]] == ["Ana López"]
    assert body["reference"]["group_level"]["level"] == 4 and body["reference"]["target_min_score"] == 60

    other, student = user("teacher"), user()
    assert client.get(f"/api/reports/classroom/{room}", headers=other[1]).status_code == 403
    assert client.get(f"/api/reports/classroom/{room}", headers=ana[1]).status_code == 403
    assert client.get(f"/api/reports/classroom/{room}").status_code == 401


def test_register_strategy_rules(world, user):
    client = world[0]
    teacher, other = user("teacher"), user("teacher")
    room, topic_id, fake = _setup(world, teacher)
    url = f"/api/reports/classroom/{room}/strategies"

    ok = client.post(url, json={"description": "Visual con Minecraft", "topic_id": str(topic_id)}, headers=teacher[1])
    assert ok.status_code == 201 and len(fake.strategies) == 1 and fake.strategies[0].topic_id == topic_id
    past = (datetime.now(UTC) - timedelta(days=20)).isoformat()
    assert client.post(url, json={"description": "Otra", "applied_at": past}, headers=teacher[1]).status_code == 201
    future = (datetime.now(UTC) + timedelta(days=10)).isoformat()
    assert client.post(url, json={"description": "Futura", "applied_at": future}, headers=teacher[1]).status_code == 422
    assert client.post(url, json={"description": "   "}, headers=teacher[1]).status_code == 422
    assert client.post(url, json={"description": "x", "topic_id": str(uuid4())}, headers=teacher[1]).status_code == 404
    assert client.post(url, json={"description": "x"}, headers=other[1]).status_code == 403


def test_student_report_access(world, user):
    client = world[0]
    teacher, ana, beto, outsider = user("teacher"), user(name="Ana"), user(name="Beto"), user()
    room, _, _ = _setup(world, teacher, ana, beto)
    url = lambda who: f"/api/reports/student/{who[0]}?classroom_id={room}"  # noqa: E731

    assert client.get(url(ana), headers=teacher[1]).json()["full_name"] == "Ana"
    assert client.get(url(ana), headers=ana[1]).status_code == 200  # el propio alumno
    assert client.get(url(ana), headers=beto[1]).status_code == 403  # no el de otro
    assert client.get(url(ana), headers=user("teacher")[1]).status_code == 403
    assert client.get(url(outsider), headers=teacher[1]).status_code == 404  # no es de esta aula


def test_teacher_overview(world, user):
    client = world[0]
    teacher, ana = user("teacher"), user(name="Ana")
    room, topic_id, fake = _setup(world, teacher, ana)
    world[1].topics[topic_id]["status"] = "review"
    res = client.get("/api/teacher/overview", headers=teacher[1]).json()
    assert res["teacher_id"] == str(teacher[0])
    [summary] = res["classrooms"]
    assert summary["id"] == str(room) and summary["invite_code"] == "ABC234" and summary["student_count"] == 1
    assert summary["overall_avg"] is None and summary["topics_pending_review"] == 1
    assert client.get("/api/teacher/overview", headers=user()[1]).status_code == 403
