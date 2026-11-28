import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import CurrentUser, get_current_student
from app.routers.classrooms import get_classroom_repository, get_events_repository
from app.schemas.lessons import AdaptLessonRequest, AdaptLessonResponse
from app.services import gemini_service, lesson_service
from app.services.classroom_repository import ClassroomRepository
from app.services.events_repository import EventsRepository

router = APIRouter(prefix="/api/lessons", tags=["Lecciones"])

Student = Annotated[CurrentUser, Depends(get_current_student)]
Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]
Events = Annotated[EventsRepository, Depends(get_events_repository)]
log = logging.getLogger(__name__)


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


@router.post("/adapt", response_model=AdaptLessonResponse)
def adapt_lesson(payload: AdaptLessonRequest, student: Student, repo: Repo, events: Events) -> AdaptLessonResponse:
    if repo.access(payload.classroom_id, student.id) != "member":
        raise _error(403, "FORBIDDEN", "No perteneces a esta aula.")
    topic = repo.get_topic_context(payload.classroom_id, payload.topic_id)
    if topic is None:
        raise _error(404, "NOT_FOUND", "No encontramos el tema.")
    material = str(topic["material_text"]).strip()
    if not material:
        raise _error(
            422,
            "NO_TEACHER_MATERIAL",
            "Tu profesor aún no ha subido material de este tema. Feyn no puede explicarlo todavía.",
        )

    # Los gustos salen del perfil guardado en la base, no de lo que envíe el cliente.
    interests = lesson_service.clean_interests(repo.get_me(student.id)["interests"])
    files = topic.get("material_files") or []
    source_id = UUID(str(files[0]["id"])) if files else payload.topic_id
    title = str(topic["title"])

    try:
        lesson = lesson_service.build_lesson(
            lambda: gemini_service.generate_lesson_draft(
                title, material, payload.modality, payload.previous_modality, interests
            ),
            topic_id=payload.topic_id,
            source_id=source_id,
            modality=payload.modality,
            material=material,
            interests=interests,
        )
    except lesson_service.LessonGroundingError as exc:
        raise _error(502, "AI_INVALID_OUTPUT", "Feyn no pudo preparar la explicación. Intenta de nuevo.") from exc
    except Exception as exc:
        raise _error(503, "AI_UNAVAILABLE", "Feyn no está disponible en este momento.") from exc
    try:
        events.record_activity(student.id)  # estudiar una lección cuenta para la racha
    except Exception:
        log.exception("No se pudo registrar la actividad")
    return lesson
