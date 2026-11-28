import { useCallback, useEffect, useState } from "react";
import { ApiRequestError } from "../services/api.ts";
import * as classrooms from "../services/classroomsApi.ts";
import * as materials from "../services/materialsApi.ts";
import type {
  CreateClassroomInput,
  CreateTopicInput,
  TeacherClassroomSummary,
  TeacherTopic,
  UploadMaterialResponse,
} from "../types/teacher.ts";

/** Aulas y temario del docente (`/api/classrooms`, `/api/classrooms/{id}/topics` y `/api/materials/upload`). */
export function useTeacherWorkspace() {
  const [classroomList, setClassrooms] = useState<TeacherClassroomSummary[]>([]);
  const [topics, setTopics] = useState<Record<string, TeacherTopic[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    classrooms
      .fetchTeacherWorkspace()
      .then((ws) => {
        if (!active) return;
        setClassrooms(ws.overview.classrooms);
        setTopics(ws.topics);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof ApiRequestError ? err.message : "No pudimos cargar tus aulas.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const createClassroom = useCallback(async (input: CreateClassroomInput) => {
    const created = await classrooms.createClassroom(input);
    setClassrooms((prev) => [...prev, created]);
    setTopics((prev) => ({ ...prev, [created.id]: [] }));
    return created;
  }, []);

  const addTopic = useCallback(
    async (classroomId: string, input: CreateTopicInput) => {
      const created = await classrooms.createTopic(classroomId, input);
      setTopics((prev) => ({ ...prev, [classroomId]: [...(prev[classroomId] ?? []), created] }));
      return created;
    },
    [],
  );

  const uploadMaterial = useCallback(
    async (classroomId: string, topicId: string, file: File): Promise<UploadMaterialResponse> => {
      const response = await materials.uploadMaterial(topicId, file);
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
                    storage_path: `${classroomId}/${topicId}/${response.material_id}`,
                    filename: response.filename,
                    mime: response.mime,
                    chars: response.extracted_chars,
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

  return { classrooms: classroomList, topics, loading, error, createClassroom, addTopic, uploadMaterial };
}
