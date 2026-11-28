import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import CurrentUser, get_current_student
from app.routers.classrooms import get_classroom_repository, get_events_repository
from app.schemas.feyn import FeynChatRequest, FeynChatResponse
from app.services.classroom_repository import ClassroomRepository
from app.services.events_repository import EventsRepository
from app.services.gemini_service import evaluate_feyn_explanation

router = APIRouter(prefix="/api/feyn", tags=["Feyn AI"])
log = logging.getLogger(__name__)

Student = Annotated[CurrentUser, Depends(get_current_student)]
Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]
Events = Annotated[EventsRepository, Depends(get_events_repository)]


def _score(raw: str) -> float | None:
    """`mastery_score` llega como texto ("72"). Un valor que no sea número se descarta en vez de guardar basura."""
    try:
        return max(0.0, min(100.0, float(str(raw).strip().rstrip("%"))))
    except ValueError:
        return None


@router.post("/chat", response_model=FeynChatResponse)
def chat_with_feyn(payload: FeynChatRequest, student: Student, repo: Repo, events: Events) -> FeynChatResponse:
    if repo.access(payload.classroom_id, student.id) != "member":
        raise HTTPException(403, {"code": "FORBIDDEN", "message": "No perteneces a esta aula."})

    topic = repo.get_topic_context(payload.classroom_id, payload.topic_id)
    if topic is None:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "No encontramos el tema."})
    material = str(topic["material_text"]).strip()
    if not material:
        raise HTTPException(
            422,
            {
                "code": "NO_TEACHER_MATERIAL",
                "message": "Tu profesor aún no ha subido material de este tema. Feyn no puede evaluarlo todavía.",
            },
        )

    try:
        result = evaluate_feyn_explanation(
            topic=str(topic["title"]),
            material=material,
            explanation=payload.student_explanation,
        )
    except Exception as exc:
        raise HTTPException(
            503, {"code": "AI_UNAVAILABLE", "message": "Feyn no está disponible en este momento."}
        ) from exc

    # Registrar el resultado alimenta reportes y rachas; si falla, el alumno igual recibe la respuesta de Feyn.
    score = _score(result.mastery_score)
    if score is not None:
        try:
            events.record_feyn_result(student.id, payload.classroom_id, payload.topic_id, score, result.missing_concepts)
        except Exception:
            log.exception("No se pudo registrar el resultado de Feyn")
    return result
