"""Material del docente en Supabase Storage (bucket privado `materials`). API_CONTRACT.md §2.1."""
import logging
import uuid
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.core.auth import CurrentUser, get_current_teacher, get_current_user
from app.core.db import get_pool
from app.schemas.materials import TopicMaterialOut, TopicMaterialsResponse, UploadMaterialResponse
from app.services import storage_service as svc
from app.services.material_repository import MaterialRepository, PostgresMaterialRepository
from app.services.storage_service import ObjectStorage, StorageError, SupabaseObjectStorage

logger = logging.getLogger("uvicorn.error")

router = APIRouter(tags=["Material"])


def get_material_repository() -> MaterialRepository:
    return PostgresMaterialRepository(get_pool())


def get_object_storage() -> ObjectStorage:
    return SupabaseObjectStorage()


Repo = Annotated[MaterialRepository, Depends(get_material_repository)]
Storage = Annotated[ObjectStorage, Depends(get_object_storage)]
AnyUser = Annotated[CurrentUser, Depends(get_current_user)]
Teacher = Annotated[CurrentUser, Depends(get_current_teacher)]


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _http(exc: StorageError) -> HTTPException:
    return _err(exc.status_code, exc.code, exc.message)


def _owned_topic(repo: MaterialRepository, topic_id: UUID, teacher: CurrentUser) -> dict[str, Any]:
    topic = repo.get_topic(topic_id)
    if topic is None:
        raise _err(404, "NOT_FOUND", "El tema no existe.")
    if UUID(str(topic["teacher_id"])) != teacher["id"]:
        raise _err(403, "FORBIDDEN", "Este tema no pertenece a tus aulas.")
    return topic


@router.post("/api/materials/upload", response_model=UploadMaterialResponse, status_code=201)
def upload_material(
    teacher: Teacher,
    repo: Repo,
    storage: Storage,
    topic_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
) -> UploadMaterialResponse:
    """Sube un PDF/PPTX (máx. 20 MB) al tema, extrae su texto y lo añade a `material_text`."""
    topic = _owned_topic(repo, topic_id, teacher)

    # Se lee un byte de más para detectar el exceso sin cargar archivos enormes en memoria.
    data = file.file.read(svc.MAX_MATERIAL_BYTES + 1)
    filename = file.filename or "archivo"
    try:
        svc.check_material_size(len(data))
        mime = svc.detect_material_mime(filename, data)
        extracted = svc.extract_text(mime, data)
    except StorageError as exc:
        raise _http(exc) from exc

    classroom_id = UUID(str(topic["classroom_id"]))
    path = svc.material_path(classroom_id, topic_id, filename)
    try:
        storage.upload(svc.MATERIALS_BUCKET, path, data, mime)
    except Exception as exc:
        logger.exception("Falló la subida a Storage (%s): %s", path, exc)
        raise _err(502, "INTERNAL", "No se pudo guardar el archivo en el almacenamiento.") from exc

    material_id = uuid.uuid4()
    display_name = filename.replace("\\", "/").split("/")[-1] or "archivo"
    entry = {
        "id": str(material_id),
        "storage_path": path,
        "filename": display_name,
        "mime": mime,
        "chars": len(extracted.text),
        "size": len(data),
    }
    try:
        repo.append_material(topic_id, entry, extracted.text)
    except (psycopg.Error, RuntimeError) as exc:
        logger.exception("Falló el UPDATE de syllabus_topics %s: %s", topic_id, exc)
        try:  # no dejar un objeto huérfano si la base de datos falló
            storage.remove(svc.MATERIALS_BUCKET, path)
        except Exception:
            logger.exception("No se pudo limpiar el objeto huérfano %s", path)
        raise _err(503, "INTERNAL", "No se pudo registrar el material en la base de datos.") from exc

    warnings = list(extracted.warnings)
    if not extracted.text:
        warnings.append("No se extrajo texto: Feyn no podrá usar este archivo (¿PDF escaneado?).")
    return UploadMaterialResponse(
        material_id=material_id,
        topic_id=topic_id,
        filename=display_name,
        mime=mime,
        extracted_chars=len(extracted.text),
        page_count=extracted.page_count,
        preview=extracted.text[:300],
        warnings=warnings,
    )


@router.get("/api/topics/{topic_id}/materials", response_model=TopicMaterialsResponse)
def list_topic_materials(topic_id: UUID, user: AnyUser, repo: Repo, storage: Storage) -> TopicMaterialsResponse:
    """Archivos del tema con URL firmada (1 h). Docente dueño del aula o alumno inscrito. Sin `material_text`."""
    topic = repo.get_topic(topic_id)
    if topic is None:
        raise _err(404, "NOT_FOUND", "El tema no existe.")
    is_owner = user["role"] == "teacher" and UUID(str(topic["teacher_id"])) == user["id"]
    is_member = user["role"] == "student" and repo.is_member(UUID(str(topic["classroom_id"])), user["id"])
    if not (is_owner or is_member):
        raise _err(403, "FORBIDDEN", "No perteneces a esta aula.")
    files = svc.sign_files(storage, svc.MATERIALS_BUCKET, list(topic["material_files"] or []))
    return TopicMaterialsResponse(
        topic_id=topic_id,
        expires_in=svc.SIGNED_URL_SECONDS,
        files=[
            TopicMaterialOut(
                id=str(f["id"]),
                filename=str(f.get("filename", "")),
                mime=str(f.get("mime", "")),
                chars=int(f.get("chars", 0)),
                size=int(f.get("size", 0)),
                url=f["url"],
            )
            for f in files
        ],
    )


@router.delete("/api/topics/{topic_id}/materials/{material_id}", status_code=204)
def delete_material(topic_id: UUID, material_id: str, teacher: Teacher, repo: Repo, storage: Storage) -> None:
    """Borra el objeto de `materials`, quita su entrada y reconstruye `material_text` con los archivos restantes."""
    topic = _owned_topic(repo, topic_id, teacher)
    files: list[dict[str, Any]] = list(topic["material_files"] or [])
    target = next((f for f in files if str(f.get("id")) == material_id), None)
    if target is None:
        raise _err(404, "NOT_FOUND", "El archivo no existe en este tema.")
    remaining = [f for f in files if f is not target]

    # El texto se reconstruye antes de borrar nada: si falla, el tema queda intacto.
    texts: list[str] = []
    try:
        for f in remaining:
            data = storage.download(svc.MATERIALS_BUCKET, str(f["storage_path"]))
            texts.append(svc.extract_text(str(f["mime"]), data).text)
    except Exception as exc:
        logger.exception("No se pudo reconstruir material_text del tema %s: %s", topic_id, exc)
        raise _err(502, "INTERNAL", "No se pudo leer el material restante del almacenamiento.") from exc

    try:
        repo.set_material(topic_id, remaining, "\n\n".join(t for t in texts if t))
    except (psycopg.Error, RuntimeError) as exc:
        logger.exception("Falló el UPDATE de syllabus_topics %s: %s", topic_id, exc)
        raise _err(503, "INTERNAL", "No se pudo actualizar el tema.") from exc
    try:
        storage.remove(svc.MATERIALS_BUCKET, str(target["storage_path"]))
    except Exception:  # la entrada ya no existe; el objeto huérfano no es accesible por nadie
        logger.exception("No se pudo borrar el objeto %s", target["storage_path"])
