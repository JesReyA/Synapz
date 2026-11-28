"""Extracción de texto del material del docente (PDF y PPTX). Funciones puras: no tocan red ni base de datos."""
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pptx import Presentation

PDF_MIME = "application/pdf"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MAX_FILE_BYTES = 20 * 1024 * 1024
# Tope de texto guardado por archivo: protege la base y los prompts de Gemini.
MAX_TEXT_CHARS = 200_000


class UnsupportedMaterial(Exception):
    """El archivo no es un PDF o PPTX válido y legible."""


@dataclass(frozen=True)
class ExtractedMaterial:
    mime: str
    text: str
    page_count: int
    warnings: list[str]


def detect_mime(filename: str, content: bytes) -> str:
    """Decide el tipo por extensión y por los primeros bytes (el `Content-Type` del cliente no es confiable)."""
    name = filename.lower()
    if name.endswith(".pdf") and content.startswith(b"%PDF"):
        return PDF_MIME
    if name.endswith(".pptx") and content.startswith(b"PK"):
        return PPTX_MIME
    raise UnsupportedMaterial("Solo se aceptan archivos PDF o PPTX.")


def _ranges(pages: list[int]) -> str:
    return ", ".join(str(p) for p in pages)


def _extract_pdf(content: bytes) -> ExtractedMaterial:
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise UnsupportedMaterial("El PDF está protegido con contraseña.")
        chunks: list[str] = []
        empty: list[int] = []
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                chunks.append(text)
            else:
                empty.append(number)
        count = len(reader.pages)
    except UnsupportedMaterial:
        raise
    except Exception as exc:  # pypdf lanza varios tipos según el daño del archivo
        raise UnsupportedMaterial("No se pudo leer el PDF.") from exc
    warnings = [f"Páginas sin texto: {_ranges(empty)}."] if empty and len(empty) < count else []
    return ExtractedMaterial(PDF_MIME, "\n\n".join(chunks), count, warnings)


def _extract_pptx(content: bytes) -> ExtractedMaterial:
    try:
        deck = Presentation(BytesIO(content))
        chunks: list[str] = []
        empty: list[int] = []
        for number, slide in enumerate(deck.slides, start=1):
            lines = [
                paragraph.text.strip()
                for shape in slide.shapes
                if shape.has_text_frame
                for paragraph in shape.text_frame.paragraphs
                if paragraph.text.strip()
            ]
            if lines:
                chunks.append("\n".join(lines))
            else:
                empty.append(number)
        count = len(deck.slides)
    except Exception as exc:
        raise UnsupportedMaterial("No se pudo leer la presentación.") from exc
    warnings = [f"Diapositivas sin texto: {_ranges(empty)}."] if empty and len(empty) < count else []
    return ExtractedMaterial(PPTX_MIME, "\n\n".join(chunks), count, warnings)


def extract_material(filename: str, content: bytes) -> ExtractedMaterial:
    mime = detect_mime(filename, content)
    result = _extract_pdf(content) if mime == PDF_MIME else _extract_pptx(content)
    text = result.text[:MAX_TEXT_CHARS]
    warnings = list(result.warnings)
    if len(result.text) > MAX_TEXT_CHARS:
        warnings.append(f"El texto se recortó a {MAX_TEXT_CHARS} caracteres.")
    if not text.strip():
        warnings.append("No se encontró texto extraíble. Sube una versión con texto seleccionable.")
    return ExtractedMaterial(result.mime, text, result.page_count, warnings)
