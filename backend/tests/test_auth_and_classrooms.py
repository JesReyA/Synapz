from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core import auth
from app.core.auth import FoundathyonUser, fetch_foundathyon_user, parse_foundathyon_user
from app.routers import classrooms, me
from app.services.classroom_repository import ClassroomError

TEACHER = uuid4()
STUDENT = uuid4()
OTHER_STUDENT = uuid4()
CLASSROOM = uuid4()


class FakeClassrooms:
    """Repositorio en memoria con la misma interfaz que `PostgresClassroomRepository`."""

    def __init__(self) -> None:
        self.codes = {"ABC234": CLASSROOM}
        self.members = {(CLASSROOM, STUDENT)}
        self.join_calls: list[tuple[str, UUID]] = []
        self.regen_calls: list[tuple[UUID, UUID]] = []

    def list_for_user(self, user_id, role):
        row = {
            "id": CLASSROOM, "name": "Mate", "subject": "Matemáticas", "subject_area": "math",
            "grade_group": "6.º B", "invite_code": "ABC234", "teacher_name": "Laura",
        }
        owns = role == "teacher" and user_id == TEACHER
        belongs = role == "student" and (CLASSROOM, user_id) in self.members
        return [row] if owns or belongs else []

    def create(self, teacher_id, name, subject, subject_area, grade_group):
        return CLASSROOM

    def get_classroom(self, classroom_id):
        return {
            "id": classroom_id, "name": "Mate", "subject": "Matemáticas", "subject_area": "math",
            "grade_group": "6.º B", "invite_code": "ABC234", "teacher_name": "Laura",
        }

    def join(self, code, student_id):
        self.join_calls.append((code, student_id))
        if code not in self.codes:
            raise ClassroomError("NOT_FOUND", 404, "El código de invitación no existe.")
        return self.codes[code]

    def regenerate_code(self, classroom_id, teacher_id):
        self.regen_calls.append((classroom_id, teacher_id))
        if teacher_id != TEACHER:
            raise ClassroomError("FORBIDDEN", 403, "No tienes permiso para esta acción.")
        return "ZZZ999"

    def get_access(self, classroom_id, user_id):
        if user_id == TEACHER:
            return "owner"
        return "member" if (classroom_id, user_id) in self.members else None

    def list_topics(self, classroom_id):
        # El repositorio real nunca selecciona `material_text`.
        return [{
            "id": uuid4(), "classroom_id": classroom_id, "title": "Fracciones", "kind": "cycle",
            "scheduled_date": None, "status": "taught", "position": 1, "material_files": [],
        }]


@pytest.fixture
def world(profiles):
    tokens: dict[str, FoundathyonUser] = {
        "t-teacher": FoundathyonUser(TEACHER, "Laura"),
        "t-student": FoundathyonUser(STUDENT, "Alex"),
        "t-other": FoundathyonUser(OTHER_STUDENT, "Mateo"),
    }

    def verify(token):
        if token not in tokens:
            raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "Sesión inválida o expirada."})
        return tokens[token]

    profiles.set_role(TEACHER, "teacher")
    repo = FakeClassrooms()
    app = FastAPI()
    app.include_router(me.router)
    app.include_router(classrooms.router)
    app.dependency_overrides[auth.get_identity_verifier] = lambda: verify
    app.dependency_overrides[auth.get_profile_store] = lambda: profiles
    app.dependency_overrides[classrooms.get_classroom_repository] = lambda: repo
    return TestClient(app), repo


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_me_requires_a_valid_session(world):
    client, _ = world
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=bearer("falso")).status_code == 401


def test_me_creates_and_returns_the_profile(world, profiles):
    client, _ = world
    res = client.get("/api/me", headers=bearer("t-student"))
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == str(STUDENT) and body["role"] == "student" and body["full_name"] == "Alex"
    assert body["onboarding_completed"] is False and body["interests"] == {}
    assert STUDENT in profiles.created


def test_join_uses_the_id_from_the_token(world):
    client, repo = world
    res = client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=bearer("t-other"))
    assert res.status_code == 200 and res.json()["classroom_id"] == str(CLASSROOM)
    assert repo.join_calls == [("ABC234", OTHER_STUDENT)]


def test_join_unknown_code_and_teacher_role(world):
    client, _ = world
    assert client.post("/api/classrooms/join", json={"code": "NOPE12"}, headers=bearer("t-student")).status_code == 404
    assert client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=bearer("t-teacher")).status_code == 403


def test_regenerate_invite_code_only_for_owner(world):
    client, repo = world
    ok = client.post(f"/api/classrooms/{CLASSROOM}/invite-code", headers=bearer("t-teacher"))
    assert ok.status_code == 200 and ok.json()["invite_code"] == "ZZZ999"
    assert repo.regen_calls == [(CLASSROOM, TEACHER)]
    assert client.post(f"/api/classrooms/{CLASSROOM}/invite-code", headers=bearer("t-student")).status_code == 403


def test_topics_require_membership_and_never_expose_material_text(world):
    client, _ = world
    assert client.get(f"/api/classrooms/{CLASSROOM}/topics", headers=bearer("t-other")).status_code == 403
    for token in ("t-student", "t-teacher"):
        res = client.get(f"/api/classrooms/{CLASSROOM}/topics", headers=bearer(token))
        assert res.status_code == 200 and "material_text" not in res.json()[0]


def test_create_classroom_is_teacher_only(world):
    client, _ = world
    body = {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}
    assert client.post("/api/classrooms", json=body, headers=bearer("t-student")).status_code == 403
    res = client.post("/api/classrooms", json=body, headers=bearer("t-teacher"))
    assert res.status_code == 201 and res.json()["invite_code"] == "ABC234"


def test_list_classrooms_by_role(world):
    client, _ = world
    assert len(client.get("/api/classrooms", headers=bearer("t-teacher")).json()) == 1
    assert len(client.get("/api/classrooms", headers=bearer("t-student")).json()) == 1
    assert client.get("/api/classrooms", headers=bearer("t-other")).json() == []


# --- Validación contra Foundathyon Accounts ---

def test_parse_foundathyon_user_accepts_wrapped_responses():
    uid = uuid4()
    assert parse_foundathyon_user({"id": str(uid), "name": "Ana"}) == FoundathyonUser(uid, "Ana")
    assert parse_foundathyon_user({"data": {"user": {"user_id": str(uid), "first_name": "Ana", "last_name": "Gil"}}}) == FoundathyonUser(uid, "Ana Gil")
    with pytest.raises(HTTPException):
        parse_foundathyon_user({"id": "no-es-uuid"})


def test_fetch_validates_token_with_jwt_info(monkeypatch):
    uid = uuid4()
    seen = {}

    def fake_get(url, headers, timeout):
        seen.update(url=url, headers=headers)
        return httpx.Response(200, json={"id": str(uid), "full_name": "Ana"}, request=httpx.Request("GET", url))

    monkeypatch.setattr(auth.httpx, "get", fake_get)
    auth._cache.clear()
    user = fetch_foundathyon_user("tok-1")
    assert user == FoundathyonUser(uid, "Ana")
    assert seen["url"].endswith("/jwt/info")
    assert seen["headers"][auth.AUTHORIZATION_HEADER] == "Bearer tok-1"
    assert seen["headers"][auth.PUBLISHABLE_KEY_HEADER] == "pk_live_test"


@pytest.mark.parametrize("status,expected", [(401, 401), (403, 401), (500, 503)])
def test_fetch_maps_foundathyon_errors(monkeypatch, status, expected):
    def fake_get(url, headers, timeout):
        return httpx.Response(status, json={}, request=httpx.Request("GET", url))

    monkeypatch.setattr(auth.httpx, "get", fake_get)
    auth._cache.clear()
    with pytest.raises(HTTPException) as err:
        fetch_foundathyon_user("tok-2")
    assert err.value.status_code == expected
