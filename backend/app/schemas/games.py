"""Juego rápido y puntos extra (API_CONTRACT.md §2.7 y §2.16). El ranking usa `app/schemas/social.py`."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class QuickGameQuestion(BaseModel):
    id: str
    prompt: str
    options: tuple[str, str]
    source: Literal["basic_operation", "class_topic"]


class QuickGameResponse(BaseModel):
    game_id: UUID
    duration_seconds: int
    questions: list[QuickGameQuestion]


class QuickGameAnswerRequest(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    choice_index: Literal[0, 1]
    response_ms: int = Field(ge=0, le=600_000)


class QuickGameAnswerResponse(BaseModel):
    correct: bool


class SubmitQuickGameRequest(BaseModel):
    game_id: UUID


class SubmitQuickGameResponse(BaseModel):
    points: int
    correct: int
    total: int
    rank: int  # posición actual en el aula


class GrantBonusPointsRequest(BaseModel):
    student_id: UUID
    points: int = Field(ge=1, le=50)
    reason: str = Field(min_length=1, max_length=140)


class GrantBonusPointsResponse(BaseModel):
    student_id: UUID
    bonus_points: int
    total_points: int


class TopicQuestion(BaseModel):
    """Pregunta de dos opciones sobre el material del docente. La redacta Gemini y la valida el servidor."""

    prompt: str = Field(description="Pregunta breve y autocontenida, de respuesta corta.")
    correct: str = Field(description="Respuesta correcta, corta (máx. 40 caracteres).")
    wrong: str = Field(description="Distractor plausible pero incorrecto, corto (máx. 40 caracteres).")
    quote: str = Field(description="Cita TEXTUAL del material (máx. 200 caracteres) que respalda la respuesta correcta.")


class TopicQuestionBatch(BaseModel):
    questions: list[TopicQuestion]
