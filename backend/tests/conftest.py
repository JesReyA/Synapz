import os
from uuid import UUID, uuid4

import pytest

# `app.core.config` exige esta variable al importarse.
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["FOUNDATHYON_AUTH_URL"] = "https://accounts.test/service/accounts/api/v1"
os.environ["FOUNDATHYON_APP_ID"] = "00000000-0000-0000-0000-00000000a99d"
os.environ["FOUNDATHYON_ISSUER"] = "foundathyon-accounts"

from app.services.adaptive_repository import AbilityRow, AttemptRecord, RecentAttempt  # noqa: E402
from app.services.socioemotional import SocioProfile  # noqa: E402


class InMemoryRepository:
    """Repositorio en memoria con la misma interfaz que `PostgresAdaptiveRepository`."""

    def __init__(self) -> None:
        self.abilities: dict[tuple[UUID, str], AbilityRow] = {}
        self.socio: dict[UUID, SocioProfile] = {}
        self.attempts: list[AttemptRecord] = []

    def get_abilities(self, student_id):
        return {d: a for (s, d), a in self.abilities.items() if s == student_id}

    def save_ability(self, student_id, ability):
        self.abilities[(student_id, ability.domain_id)] = ability

    def get_socio(self, student_id):
        return self.socio.get(student_id, SocioProfile())

    def save_socio(self, student_id, profile):
        self.socio[student_id] = profile

    def recent_attempts(self, student_id, limit):
        mine = [a for a in self.attempts if a.student_id == student_id]
        return [RecentAttempt(a.score_ratio, a.is_rapid_guess) for a in reversed(mine)][:limit]

    def insert_attempt(self, record):
        self.attempts.append(record)
        return uuid4()


class InMemoryProfiles:
    """Perfiles en memoria con la misma interfaz que `PostgresProfileStore`."""

    def __init__(self) -> None:
        self.roles: dict[UUID, str] = {}
        self.created: list[UUID] = []

    def ensure_profile(self, user_id, full_name):
        if user_id not in self.roles:
            self.roles[user_id] = "student"
            self.created.append(user_id)
        return self.roles[user_id]


@pytest.fixture
def profiles() -> InMemoryProfiles:
    return InMemoryProfiles()


@pytest.fixture
def repo() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def student_id() -> UUID:
    return uuid4()
