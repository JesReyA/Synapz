import os
from uuid import UUID, uuid4

import pytest

# `app.core.config` exige esta variable al importarse.
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ.setdefault("FOUNDATHYON_PUBLISHABLE_KEY", "pk_live_test")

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
        self.rows: dict[UUID, dict] = {}
        self.created: list[UUID] = []

    def set_role(self, user_id, role):
        self.sync_profile(user_id, "")
        self.rows[user_id]["role"] = role

    def sync_profile(self, user_id, full_name):
        row = self.rows.get(user_id)
        if row is None:
            row = {
                "id": user_id,
                "role": "student",
                "full_name": full_name,
                "interests": {},
                "onboarding_completed": False,
            }
            self.rows[user_id] = row
            self.created.append(user_id)
        elif full_name:
            row["full_name"] = full_name
        return dict(row)


@pytest.fixture
def profiles() -> InMemoryProfiles:
    return InMemoryProfiles()


@pytest.fixture
def repo() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def student_id() -> UUID:
    return uuid4()
