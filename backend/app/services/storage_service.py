"""Supabase Storage (buckets privados `materials` y `reading-audio`) y extracción de texto.

Usa el cliente con la clave de servicio, así que omite RLS: toda verificación de rol y de aula ocurre antes,
en el router. Los binarios nunca llegan al frontend; solo URLs firmadas de corta duración.
"""
import io
import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.supabase_client import get_supabase_client

MATERIALS_BUCKET = "materials"
READING_AUDIO_BUCKET = "reading-audio"

PDF_MIME = "application/pdf"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MATERIAL_MIMES = {".pdf": PDF_MIME, ".pptx": PPTX_MIME}
MAX_MATERIAL_BYTES = 20 * 1024 * 1024

AUDIO_MIMES = ("audio/webm", "audio/ogg", "audio/mp4", "audio/wav")
MAX_AUDIO_BYTES = 10 * 1024 * 1024

SIGNED_URL_SECONDS = 3600


class StorageError(Exception):
    """Error de negocio con el código de `ApiError` y su estado HTTP."""

    def __init__(self, code: str, status_code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message


@dataclass
class ExtractedText:
    text: str
    page_count: int
    warnings: list[str] = field(default_factory=list)


class ObjectStorage(Protocol):
    def upload(self, bucket: str, path: str, data: bytes, content_type: str) -> None: ...
    def download(self, bucket: str, path: str) -> bytes: ...
    def remove(self, bucket: str, path: str) -> None: ...
    def signed_url(self, bucket: str, path: str, expires_in: int = SIGNED_URL_SECONDS) -> str: ...


class SupabaseObjectStorage:
    """Implementación real sobre `supabase-py`."""

    def upload(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        get_supabase_client().storage.from_(bucket).upload(path, data, {"content-type": content_type, "upsert": "false"})

    def download(self, bucket: str, path: str) -> bytes:
        return get_supabase_client().storage.from_(bucket).download(path)

    def remove(self, bucket: str, path: str) -> None:
        get_supabase_client().storage.from_(bucket).remove([path])

    def signed_url(self, bucket: str, path: str, expires_in: int = SIGNED_URL_SECONDS) -> str:
        res = get_supabase_client().storage.from_(bucket).create_signed_url(path, expires_in)
        url = res.get("signedURL") or res.get("signedUrl") if isinstance(res, dict) else None
        if not url:
            raise StorageError("INTERNAL", 502, "No se pudo firmar la URL del archivo.")
        return str(url)


# ---------------------------------------------------------------- validación y nombres


def detect_material_mime(filename: str, data: bytes) -> str:
    """MIME según extensión y firma del archivo. El `Content-Type` del cliente no es de fiar."""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mime = MATERIAL_MIMES.get(ext)
    if mime is None:
        raise StorageError("UNSUPPORTED_FILE", 415, "Solo se aceptan archivos .pdf y .pptx.")
    # PDF: "%PDF-" (puede haber basura previa, el estándar tolera 1024 bytes). PPTX: ZIP ("PK").
    if mime == PDF_MIME and b"%PDF-" not in data[:1024]:
        raise StorageError("UNSUPPORTED_FILE", 415, "El archivo no es un PDF válido.")
    if mime == PPTX_MIME and not data.startswith(b"PK"):
        raise StorageError("UNSUPPORTED_FILE", 415, "El archivo no es un PPTX válido.")
    return mime


def check_material_size(size: int) -> None:
    if size > MAX_MATERIAL_BYTES:
        raise StorageError("FILE_TOO_LARGE", 413, "El archivo supera los 20 MB.")
    if size == 0:
        raise StorageError("UNSUPPORTED_FILE", 415, "El archivo está vacío.")


def safe_filename(filename: str) -> str:
    """Nombre sin directorios ni caracteres que Storage rechaza en las llaves de objeto."""
    base = re.split(r"[\\/]", filename)[-1].strip() or "archivo"
    base = re.sub(r"[^\w.\- ]", "_", base, flags=re.UNICODE)
    # Storage solo admite ASCII en la llave; se normalizan los acentos.
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode().replace(" ", "_")
    return base[-120:] or "archivo"


def material_path(classroom_id: uuid.UUID, topic_id: uuid.UUID, filename: str) -> str:
    return f"{classroom_id}/{topic_id}/{uuid.uuid4()}_{safe_filename(filename)}"


def audio_path(student_id: uuid.UUID, reading_session_id: uuid.UUID, attempt: int, mime: str) -> str:
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/wav": "wav"}[mime]
    return f"{student_id}/{reading_session_id}/{attempt}_{uuid.uuid4()}.{ext}"


def check_audio(mime: str, size: int) -> str:
    """Valida un audio de lectura. Acepta `audio/webm;codecs=opus` y similares."""
    base = mime.split(";")[0].strip().lower()
    if base not in AUDIO_MIMES:
        raise StorageError("UNSUPPORTED_FILE", 415, "Formato de audio no admitido.")
    if size > MAX_AUDIO_BYTES:
        raise StorageError("FILE_TOO_LARGE", 413, "El audio supera los 10 MB.")
    if size == 0:
        raise StorageError("UNSUPPORTED_FILE", 415, "El audio está vacío.")
    return base


# ---------------------------------------------------------------- extracción de texto


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", text.replace("\x00", ""))).strip()


def extract_pdf(data: bytes) -> ExtractedText:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise StorageError("UNSUPPORTED_FILE", 415, "El PDF está protegido con contraseña.")
        pages = [(p.extract_text() or "").strip() for p in reader.pages]
    except StorageError:
        raise
    except (PyPdfError, ValueError, KeyError, OSError) as exc:
        raise StorageError("UNSUPPORTED_FILE", 415, "No se pudo leer el PDF.") from exc
    empty = [str(i) for i, t in enumerate(pages, 1) if not t]
    warnings = [f"Páginas sin texto: {', '.join(empty)}"] if empty else []
    return ExtractedText(_clean("\n\n".join(t for t in pages if t)), len(pages), warnings)


def extract_pptx(data: bytes) -> ExtractedText:
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:  # python-pptx lanza excepciones heterogéneas con archivos corruptos
        raise StorageError("UNSUPPORTED_FILE", 415, "No se pudo leer el PPTX.") from exc
    slides: list[str] = []
    for slide in prs.slides:
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
        if slide.has_notes_slide:
            parts.append(slide.notes_slide.notes_text_frame.text)
        slides.append("\n".join(p for p in parts if p.strip()).strip())
    empty = [str(i) for i, t in enumerate(slides, 1) if not t]
    warnings = [f"Diapositivas sin texto: {', '.join(empty)}"] if empty else []
    return ExtractedText(_clean("\n\n".join(t for t in slides if t)), len(slides), warnings)


def extract_text(mime: str, data: bytes) -> ExtractedText:
    return extract_pdf(data) if mime == PDF_MIME else extract_pptx(data)


def sign_files(storage: ObjectStorage, bucket: str, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Devuelve cada entrada de `material_files` con una URL firmada. Una ruta rota no tumba el listado."""
    out: list[dict[str, Any]] = []
    for f in files:
        try:
            url: str | None = storage.signed_url(bucket, str(f["storage_path"]), SIGNED_URL_SECONDS)
        except Exception:
            url = None
        out.append({**f, "url": url})
    return out
