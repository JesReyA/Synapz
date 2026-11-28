import { useCallback, useEffect, useState } from "react";
import * as service from "../services/mockTeacher.ts";
import * as storageApi from "../lib/storageApi.ts";
import type {
  CreateClassroomInput,
  CreateTopicInput,
  TeacherClassroomSummary,
  TeacherTopic,
  UploadMaterialResponse,
} from "../types/teacher.ts";

/** Aulas y temario del docente. Hoy usa el mock; después, `/api/teacher/overview` y Supabase. */
export function useTeacherWorkspace() {
  const [classrooms, setClassrooms] = useState<TeacherClassroomSummary[]>([]);
  const [topics, setTopics] = useState<Record<string, TeacherTopic[]>>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    void service.fetchTeacherWorkspace().then((ws) => {
      if (!active) return;
      setClassrooms(ws.overview.classrooms);
      setTopics(ws.topics);
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  const createClassroom = useCallback(async (input: CreateClassroomInput) => {
    const created = await service.createClassroom(input);
    setClassrooms((prev) => [...prev, created]);
    setTopics((prev) => ({ ...prev, [created.id]: [] }));
    return created;
  }, []);

  const addTopic = useCallback(
    async (classroomId: string, input: CreateTopicInput) => {
      const created = await service.createTopic(classroomId, input, (topics[classroomId]?.length ?? 0) + 1);
      setTopics((prev) => ({ ...prev, [classroomId]: [...(prev[classroomId] ?? []), created] }));
      return created;
    },
    [topics],
  );

  const uploadMaterial = useCallback(
    async (classroomId: string, topicId: string, file: File): Promise<UploadMaterialResponse> => {
      // Los temas de demostración (`t-mate-1`) no existen en la base de datos: se simulan. Los reales suben al backend.
      const real = storageApi.isRealId(topicId);
      const response = real ? await storageApi.uploadMaterial(topicId, file) : await service.uploadMaterial(topicId, file);
      setTopics((prev) => ({
        ...prev,
        [classroomId]: (prev[classroomId] ?? []).map((t) =>
          t.id === topicId
            ? {
                ...t,
                material_files: [
                  ...t.material_files,
                  {
                    id: response.material_id,
                    storage_path: real ? "" : `materials/${classroomId}/${response.filename}`, // la ruta real solo la conoce el backend
                    filename: response.filename,
                    mime: response.mime,
                    chars: response.extracted_chars,
                    ...(real ? { size: file.size } : {}),
                  },
                ],
              }
            : t,
        ),
      }));
      return response;
    },
    [],
  );

  const removeMaterial = useCallback(async (classroomId: string, topicId: string, materialId: string) => {
    if (storageApi.isRealId(topicId)) await storageApi.deleteMaterial(topicId, materialId);
    setTopics((prev) => ({
      ...prev,
      [classroomId]: (prev[classroomId] ?? []).map((t) =>
        t.id === topicId ? { ...t, material_files: t.material_files.filter((f) => f.id !== materialId) } : t,
      ),
    }));
  }, []);

  return { classrooms, topics, loading, createClassroom, addTopic, uploadMaterial, removeMaterial };
}
