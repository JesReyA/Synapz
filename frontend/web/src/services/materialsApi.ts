import { validateMaterialFile } from "../lib/materialFiles.ts";
import type { UploadMaterialResponse } from "../types/teacher.ts";
import { apiFetch } from "./api.ts";

/** `POST /api/materials/upload` (API_CONTRACT.md §2.1). El backend extrae el texto y guarda el archivo. */
export async function uploadMaterial(topicId: string, file: File): Promise<UploadMaterialResponse> {
  const invalid = validateMaterialFile(file);
  if (invalid) throw new Error(invalid);
  const formData = new FormData();
  formData.append("topic_id", topicId);
  formData.append("file", file);
  return apiFetch<UploadMaterialResponse>("/api/materials/upload", { method: "POST", formData, timeoutMs: 120_000 });
}
