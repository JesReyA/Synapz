from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import CurrentUser, get_current_student
from app.routers.classrooms import get_classroom_repository
from app.schemas.feyn import FeynChatRequest, FeynChatResponse
from app.services.classroom_repository import ClassroomRepository
from app.services.gemini_service import evaluate_feyn_explanation

router = APIRouter(prefix="/api/feyn", tags=["Feyn AI"])

Student = Annotated[CurrentUser, Depends(get_current_student)]
Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]


@router.post("/chat", response_model=FeynChatResponse)
def chat_with_feyn(payload: FeynChatRequest, student: Student, repo: Repo) -> FeynChatResponse:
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
        return evaluate_feyn_explanation(
            topic=str(topic["title"]),
            material=material,
            explanation=payload.student_explanation,
        )
    except Exception as exc:
        raise HTTPException(
            503, {"code": "AI_UNAVAILABLE", "message": "Feyn no está disponible en este momento."}
        ) from exc
