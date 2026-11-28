from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core import auth
from app.core.auth import FoundathyonUser
from app.routers import adaptive

BODY = {
    "game_id": "sudoku",
    "level": "facil",
    "completed": True,
    "general": {"total_duration_ms": 90_000},
    "metrics": {"error_count": 1},
}


class FakeVerifier:
    """Sustituye la llamada a Foundathyon: cada token válido corresponde a un usuario."""

    def __init__(self) -> None:
        self.users: dict[str, FoundathyonUser] = {}

    def __call__(self, token: str) -> FoundathyonUser:
        user = self.users.get(token)
        if user is None:
            raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "Sesión inválida o expirada."})
        return user


@pytest.fixture
def verifier() -> FakeVerifier:
    return FakeVerifier()


@pytest.fixture
def client(repo, profiles, verifier):
    app = FastAPI()
    app.include_router(adaptive.router)
    app.dependency_overrides[adaptive.get_adaptive_repository] = lambda: repo
    app.dependency_overrides[auth.get_profile_store] = lambda: profiles
    app.dependency_overrides[auth.get_identity_verifier] = lambda: verifier
    return TestClient(app)


@pytest.fixture
def login(profiles, verifier):
    """Crea un token válido. El rol sale del perfil en la base, no del token."""

    def make(role="student", name="Alex") -> dict[str, str]:
        user_id = uuid4()
        token = f"token-{user_id}"
        verifier.users[token] = FoundathyonUser(id=user_id, full_name=name)
        if role != "student":
            profiles.set_role(user_id, role)
        return {"Authorization": f"Bearer {token}"}

    return make


def test_requires_token(client, login):
    assert client.post("/api/adaptive/game-attempts", json=BODY).status_code == 401
    bad = {"Authorization": "Bearer no-existe"}
    assert client.get("/api/adaptive/profile", headers=bad).status_code == 401


def test_teacher_is_forbidden(client, login):
    res = client.get("/api/adaptive/profile", headers=login(role="teacher"))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "FORBIDDEN"


def test_first_access_creates_student_profile(client, login, profiles):
    assert client.get("/api/adaptive/profile", headers=login()).status_code == 200
    assert len(profiles.created) == 1


def test_submit_and_read_back(client, login):
    headers = login()
    res = client.post("/api/adaptive/game-attempts", json=BODY, headers=headers)
    assert res.status_code == 200
    assert res.json()["ability"]["domain_id"] == "MATH"
    profile = client.get("/api/adaptive/profile", headers=headers).json()
    assert profile["reference_level"]["framework"] == "PISA"


def test_unscored_game_returns_contract_error(client, login):
    body = {**BODY, "game_id": "ajedrez", "metrics": {}}
    res = client.post("/api/adaptive/game-attempts", json=body, headers=login())
    assert res.status_code == 422 and res.json()["detail"]["code"] == "VALIDATION_ERROR"


def test_unknown_game_is_rejected(client, login):
    assert client.get("/api/adaptive/difficulty/otro", headers=login()).status_code == 422


def test_difficulty_endpoint(client, login):
    res = client.get("/api/adaptive/difficulty/memorama", headers=login())
    assert res.status_code == 200 and res.json()["recommended_level"] == "medio"


def test_uuid_type_is_used_for_student_id(client, login, repo):
    client.post("/api/adaptive/game-attempts", json=BODY, headers=login())
    assert isinstance(repo.attempts[0].student_id, UUID)
