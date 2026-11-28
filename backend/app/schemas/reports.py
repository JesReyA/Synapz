"""Modelos compartidos de reportes. Espejo de API_CONTRACT.md §2.8."""

import datetime as dt
from uuid import UUID

from pydantic import BaseModel, Field


class TrendPoint(BaseModel):
    date: dt.date
    score: float = Field(ge=0, le=100)


class InflectionPoint(BaseModel):
    strategy_id: UUID
    applied_at: dt.datetime
    description: str
    avg_before: float
    avg_after: float
    delta: float  # avg_after - avg_before, en puntos porcentuales
    topic_id: UUID | None = None


class CreateStrategyRequest(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    applied_at: dt.datetime | None = None  # por defecto, ahora
    topic_id: UUID | None = None


class CreateStrategyResponse(BaseModel):
    strategy_id: UUID


# --- Reporte individual (API_CONTRACT.md §2.9) ---


class StudentGap(BaseModel):
    topic_id: UUID
    title: str


class StudentDiagnosticsSummary(BaseModel):
    prior_knowledge_score: float | None = None
    mental_math_score: float | None = None
    gaps: list[StudentGap]  # temas previos con rezago
    invalidated_attempts: int = Field(ge=0)


class StudentTopicScore(BaseModel):
    topic_id: UUID
    title: str
    score: float = Field(ge=0, le=100)
    trend: list[TrendPoint]


class ReadingSummary(BaseModel):
    sessions: int = Field(ge=0)
    avg_audio_score: float | None = None
    best_audio_score: float | None = None


class FeynSummary(BaseModel):
    sessions: int = Field(ge=0)
    mastered_topics: list[str]
    frequent_struggles: list[str]


class QuickGameSummary(BaseModel):
    games: int = Field(ge=0)
    best_points: int = Field(ge=0)
    current_rank: int | None = None


class StudentReport(BaseModel):
    student_id: UUID
    classroom_id: UUID
    full_name: str
    generated_at: dt.datetime
    interests_summary: list[str]
    diagnostics: StudentDiagnosticsSummary
    topics: list[StudentTopicScore]
    reading: ReadingSummary
    feyn: FeynSummary
    quick_game: QuickGameSummary
    inflection_points: list[InflectionPoint]
    recommendations: list[str]
