"""Archivos privados en Supabase Storage. Único uso de Supabase en el backend; el frontend nunca lo toca."""
from typing import Protocol

MATERIALS_BUCKET = "materials"


class MaterialStorage(Protocol):
    def upload(self, path: str, content: bytes, mime: str) -> None: ...


class SupabaseMaterialStorage:
    def upload(self, path: str, content: bytes, mime: str) -> None:
        from app.core.supabase_client import get_supabase_client

        get_supabase_client().storage.from_(MATERIALS_BUCKET).upload(
            path, content, {"content-type": mime, "upsert": "false"}
        )
