/**
 * Perfil propio, aulas y temas (API_CONTRACT.md §3). Convierte las respuestas del backend a los tipos de la UI.
 * El backend nunca envía `material_text` a los alumnos: solo lista los archivos del tema.
 */
import type { MeResponse, MeUpdate } from "../types/auth.ts";
import type {
  ClassroomSummary,
  InterestProfile,
  JoinClassResult,
  Modality,
  SubjectAccent,
  SyllabusTopic,
  TopicKind,
  TopicMaterial,
  TopicStatus,
} from "../types/classes.ts";
import type {
  CreateClassroomInput,
  CreateTopicInput,
  MaterialFile,
  TeacherClassroomSummary,
  TeacherOverviewResponse,
  TeacherTopic,
} from "../types/teacher.ts";
import type { SubjectArea } from "../types/progress.ts";
import { ApiRequestError, apiFetch } from "./api.ts";

/* ---------- Respuestas del backend (backend/app/schemas/classrooms.py) ---------- */

interface ClassroomResponse {
  id: string;
  name: string;
  subject: string;
  subject_area: SubjectArea;
  grade_group: string;
  teacher_id: string;
  teacher_name: string;
  created_at: string;
  invite_code: string | null;
  student_count: number | null;
}

interface TopicResponse {
  id: string;
  classroom_id: string;
  title: string;
  kind: TopicKind;
  scheduled_date: string | null;
  status: TopicStatus;
  position: number;
  material_files: MaterialFile[];
}

/* ---------- Perfil ---------- */

export function fetchMe(): Promise<MeResponse> {
  return apiFetch<MeResponse>("/api/me");
}

export function updateMe(changes: MeUpdate): Promise<MeResponse> {
  return apiFetch<MeResponse>("/api/me", { method: "PATCH", body: changes });
}

const MODALITIES: readonly string[] = ["visual", "reading", "auditory"];

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((v) => typeof v === "string");
}

/** `profiles.interests` es JSON libre: solo se acepta con la forma de `InterestProfile`. */
function toInterestProfile(raw: Record<string, unknown>): InterestProfile | null {
  const { likes, hobbies, daily_activities, aspirations, improvement_areas, preferred_modality } = raw;
  if (
    !isStringArray(likes) ||
    !isStringArray(hobbies) ||
    !isStringArray(daily_activities) ||
    !isStringArray(aspirations) ||
    !isStringArray(improvement_areas) ||
    typeof preferred_modality !== "string" ||
    !MODALITIES.includes(preferred_modality)
  ) {
    return null;
  }
  return {
    likes,
    hobbies,
    daily_activities,
    aspirations,
    improvement_areas,
    preferred_modality: preferred_modality as Modality,
  };
}

/** Perfil de aprendizaje del alumno, o `null` si todavía no lo ha llenado. */
export async function fetchInterestProfile(): Promise<InterestProfile | null> {
  const me = await fetchMe();
  return me.onboarding_completed ? toInterestProfile(me.interests) : null;
}

export async function saveInterestProfile(profile: InterestProfile): Promise<InterestProfile> {
  const me = await updateMe({ interests: { ...profile }, onboarding_completed: true });
  return toInterestProfile(me.interests) ?? profile;
}

/* ---------- Alumno ---------- */

const ACCENT: Record<SubjectArea, SubjectAccent> = { math: "blue", reading: "violet", science: "teal" };

function mimeKind(mime: string): TopicMaterial["kind"] {
  if (mime === "application/pdf") return "pdf";
  return mime.includes("presentation") ? "pptx" : "notes";
}

function toStudentTopic(topic: TopicResponse): SyllabusTopic {
  return {
    id: topic.id,
    classroom_id: topic.classroom_id,
    title: topic.title,
    kind: topic.kind,
    status: topic.status,
    scheduled_date: topic.scheduled_date ?? "",
    position: topic.position,
    // El avance del alumno por tema llega con `GET /api/progress/me` (§2.10), que aún no existe.
    student_state: "not_started",
    materials: topic.material_files.map((f) => ({
      id: f.id,
      filename: f.filename,
      kind: mimeKind(f.mime),
      pages: null,
    })),
  };
}

function toClassroomSummary(room: ClassroomResponse, topics: TopicResponse[]): ClassroomSummary {
  return {
    id: room.id,
    name: room.name,
    subject: room.subject,
    subject_area: room.subject_area,
    grade_group: room.grade_group,
    teacher_name: room.teacher_name,
    accent: ACCENT[room.subject_area],
    progress: null,
    diagnostic_pending: false,
    topics: topics.map(toStudentTopic),
  };
}

function fetchTopics(classroomId: string): Promise<TopicResponse[]> {
  return apiFetch<TopicResponse[]>(`/api/classrooms/${classroomId}/topics`);
}

/** Aulas del alumno con sus temas. */
export async function fetchMyClasses(): Promise<ClassroomSummary[]> {
  const rooms = await apiFetch<ClassroomResponse[]>("/api/classrooms");
  return Promise.all(rooms.map(async (room) => toClassroomSummary(room, await fetchTopics(room.id))));
}

/** `POST /api/classrooms/join`. */
export async function joinClassroom(code: string, alreadyJoined: string[]): Promise<JoinClassResult> {
  try {
    const { classroom_id } = await apiFetch<{ classroom_id: string }>("/api/classrooms/join", {
      method: "POST",
      body: { code: code.trim() },
    });
    if (alreadyJoined.includes(classroom_id)) return { ok: false, message: "Ya perteneces a esta aula." };
    const rooms = await apiFetch<ClassroomResponse[]>("/api/classrooms");
    const room = rooms.find((r) => r.id === classroom_id);
    if (!room) return { ok: false, message: "Te uniste, pero no pudimos cargar el aula. Recarga la página." };
    return { ok: true, classroom: toClassroomSummary(room, await fetchTopics(classroom_id)) };
  } catch (err) {
    if (err instanceof ApiRequestError && err.code === "NOT_FOUND") {
      return { ok: false, message: "El código no existe. Revisa que esté bien escrito." };
    }
    return { ok: false, message: err instanceof ApiRequestError ? err.message : "No se pudo unir al aula." };
  }
}

/* ---------- Docente ---------- */

function toTeacherClassroom(room: ClassroomResponse, topics: TopicResponse[]): TeacherClassroomSummary {
  return {
    id: room.id,
    name: room.name,
    subject: room.subject,
    subject_area: room.subject_area,
    grade_group: room.grade_group,
    invite_code: room.invite_code ?? "",
    student_count: room.student_count ?? 0,
    // Promedio y alumnos en riesgo vienen de `GET /api/reports/classroom/{id}` (§2.8), que aún no existe.
    overall_avg: null,
    at_risk_count: 0,
    topics_pending_review: topics.filter((t) => t.status === "review").length,
  };
}

function toTeacherTopic(topic: TopicResponse): TeacherTopic {
  return {
    id: topic.id,
    classroom_id: topic.classroom_id,
    title: topic.title,
    kind: topic.kind,
    scheduled_date: topic.scheduled_date ?? "",
    status: topic.status,
    position: topic.position,
    material_files: topic.material_files,
  };
}

/** Aulas del docente y su temario. */
export async function fetchTeacherWorkspace(): Promise<{
  overview: TeacherOverviewResponse;
  topics: Record<string, TeacherTopic[]>;
}> {
  const [me, rooms] = await Promise.all([fetchMe(), apiFetch<ClassroomResponse[]>("/api/classrooms")]);
  const topicLists = await Promise.all(rooms.map((room) => fetchTopics(room.id)));
  return {
    overview: {
      teacher_id: me.id,
      generated_at: new Date().toISOString(),
      classrooms: rooms.map((room, i) => toTeacherClassroom(room, topicLists[i] ?? [])),
    },
    topics: Object.fromEntries(rooms.map((room, i) => [room.id, (topicLists[i] ?? []).map(toTeacherTopic)])),
  };
}

/** `POST /api/classrooms`. El código de invitación lo genera la base de datos. */
export async function createClassroom(input: CreateClassroomInput): Promise<TeacherClassroomSummary> {
  const room = await apiFetch<ClassroomResponse>("/api/classrooms", { method: "POST", body: input });
  return toTeacherClassroom(room, []);
}

/** `POST /api/classrooms/{id}/topics`. */
export async function createTopic(classroomId: string, input: CreateTopicInput): Promise<TeacherTopic> {
  const topic = await apiFetch<TopicResponse>(`/api/classrooms/${classroomId}/topics`, {
    method: "POST",
    body: { title: input.title, kind: input.kind, scheduled_date: input.scheduled_date || null },
  });
  return toTeacherTopic(topic);
}
