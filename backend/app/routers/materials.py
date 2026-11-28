import re
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.core.security import CurrentUser, get_current_teacher
from app.routers.classrooms import get_classroom_repository
from app.schemas.materials import UploadMaterialResponse
from app.services.classroom_repository import ClassroomRepository
from app.services.material_extractor import MAX_FILE_BYTES, UnsupportedMaterial, extract_material
from app.services.storage_service import MaterialStorage, SupabaseMaterialStorage

router = APIRouter(prefix="/api/materials", tags=["Material del docente"])


def get_material_storage() -> MaterialStorage:
    return SupabaseMaterialStorage()


Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]
Repo = Annotated[ClassroomRepository, Depends(get_classroom_repository)]
Storage = Annotated[MaterialStorage, Depends(get_material_storage)]


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _safe_name(filename: str) -> str:
    """Nombre apto para una ruta de Storage: sin carpetas ni caracteres raros."""
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "archivo"


@router.post("/upload", response_model=UploadMaterialResponse, status_code=201)
def upload_material(
    teacher: Teacher,
    repo: Repo,
    storage: Storage,
    topic_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
) -> UploadMaterialResponse:
    classroom_id = repo.topic_classroom(topic_id)
    if classroom_id is None:
        raise _error(404, "NOT_FOUND", "No encontramos el tema.")
    if repo.access(classroom_id, teacher.id) != "owner":
        raise _error(403, "FORBIDDEN", "Solo el docente de esta aula puede subir material.")

    content = file.file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise _error(413, "FILE_TOO_LARGE", "El archivo supera el máximo de 20 MB.")
    filename = file.filename or "archivo"
    try:
        extracted = extract_material(filename, content)
    except UnsupportedMaterial as exc:
        raise _error(415, "UNSUPPORTED_FILE", str(exc)) from exc

    material_id = uuid4()
    path = f"{classroom_id}/{topic_id}/{material_id}-{_safe_name(filename)}"
    try:
        storage.upload(path, content, extracted.mime)
    except Exception as exc:  # el cliente de Supabase lanza tipos propios según el fallo
        raise _error(503, "INTERNAL", "No se pudo guardar el archivo. Inténtalo de nuevo.") from exc

    repo.add_material(
        topic_id,
        {
            "id": str(material_id),
            "storage_path": path,
            "filename": filename,
            "mime": extracted.mime,
            "chars": len(extracted.text),
        },
        extracted.text,
    )
    return UploadMaterialResponse(
        material_id=material_id,
        topic_id=topic_id,
        filename=filename,
        mime=extracted.mime,
        extracted_chars=len(extracted.text),
        page_count=extracted.page_count,
        preview=extracted.text[:300],
        warnings=extracted.warnings,
    )
