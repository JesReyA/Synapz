"""Lección adaptada anclada al material del docente (Regla de Oro).

Gemini redacta la lección, pero el servidor comprueba que cada cita de `grounding` aparece literalmente en el
material del tema. Una lección sin ninguna cita verificable no se devuelve.
"""
import re
from collections.abc import Callable
from uuid import UUID

from app.schemas.lessons import AdaptLessonResponse, Grounding, LessonDraft, Modality

MAX_QUOTE_CHARS = 200
MAX_INTERESTS = 8
MAX_INTEREST_CHARS = 40
ATTEMPTS = 2  # un reintento si la salida no se puede anclar


class LessonGroundingError(Exception):
    """Gemini no devolvió una lección que se pueda anclar al material."""


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def clean_interests(raw: object) -> list[str]:
    """Gustos y pasatiempos del perfil (JSON libre): solo textos cortos, sin duplicados."""
    if not isinstance(raw, dict):
        return []
    found: list[str] = []
    for key in ("likes", "hobbies"):
        values = raw.get(key)
        if isinstance(values, list):
            found += [v.strip()[:MAX_INTEREST_CHARS] for v in values if isinstance(v, str) and v.strip()]
    return list(dict.fromkeys(found))[:MAX_INTERESTS]


def verified_quotes(quotes: list[str], material: str) -> list[str]:
    """Citas que aparecen literalmente (sin importar espacios ni mayúsculas) en el material."""
    haystack = _normalize(material)
    result: list[str] = []
    for quote in quotes:
        cleaned = quote.strip()[:MAX_QUOTE_CHARS]
        if cleaned and _normalize(cleaned) in haystack and cleaned not in result:
            result.append(cleaned)
    return result


def build_lesson(
    generate: Callable[[], LessonDraft],
    *,
    topic_id: UUID,
    source_id: UUID,
    modality: Modality,
    material: str,
    interests: list[str],
) -> AdaptLessonResponse:
    for _ in range(ATTEMPTS):
        draft = generate()
        quotes = verified_quotes(draft.quotes, material)
        if not quotes or not draft.blocks:
            continue
        auditory = modality == "auditory"
        return AdaptLessonResponse(
            topic_id=topic_id,
            modality=modality,
            title=draft.title,
            blocks=[
                b if modality == "visual" else b.model_copy(update={"visual_description": None}) for b in draft.blocks
            ],
            narration_script=(draft.narration_script or None) if auditory else None,
            mnemonic_song=(draft.mnemonic_song or None) if auditory else None,
            # Solo se reportan gustos que el alumno realmente declaró.
            interests_used=[i for i in draft.interests_used if i in interests],
            grounding=[Grounding(source_id=source_id, topic_id=topic_id, quote=q) for q in quotes],
        )
    raise LessonGroundingError()
