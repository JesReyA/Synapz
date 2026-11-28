# API_CONTRACT.md — Synapz + Feyn

Contrato entre `frontend/web` (TypeScript) y `backend` (FastAPI + Pydantic v2) y esquema de datos en PostgreSQL de Foundathyon. Los archivos binarios (material del docente y audios) viven en Supabase Storage y solo los toca el backend.
Cualquier cambio se hace primero aquí, luego en `backend/app/schemas/` y en `frontend/web/src/types/`.

## 0. Convenciones

- Base URL: `VITE_API_URL` (por ejemplo `https://api.synapz.app`, sin `/api` ni barra final). Todas las rutas empiezan por `/api`.
- Auth: `Authorization: Bearer <token de sesión de Foundathyon>` en todas las rutas (salvo `/health`). El backend valida el token (Foundathyon Auth, `api.foundathyon.com`, con Google OAuth2 o correo y contraseña), obtiene el UUID del usuario y lee su rol (`teacher` | `student`) de `public.profiles.role`. El rol nunca se toma del token ni de lo que envía el cliente.
- Acceso a datos: el frontend no se conecta a ninguna base de datos. Todo acceso a PostgreSQL pasa por el backend (desplegado en Render), que en cada petición verifica el rol y la pertenencia al aula (`classrooms.teacher_id` para el docente, `classroom_members.student_id` para el alumno). Las respuestas dirigidas a alumnos omiten `syllabus_topics.material_text`.
- Primer acceso: la primera vez que el backend valida la sesión de un usuario, crea su fila en `public.profiles` con `INSERT INTO public.profiles (id, role, full_name) ... ON CONFLICT (id) DO NOTHING`. El rol inicial es `student`. No hay triggers sobre tablas de autenticación.
- JSON en `snake_case`. IDs `uuid` como `string`. Fechas ISO 8601 UTC como `string`.
- Cuerpo `application/json`, salvo los endpoints `multipart/form-data` indicados.
- Error uniforme:

```ts
export interface ApiError {
  code:
    | "VALIDATION_ERROR"
    | "UNAUTHORIZED"
    | "FORBIDDEN"
    | "NOT_FOUND"
    | "NO_TEACHER_MATERIAL"
    | "UNSUPPORTED_FILE"
    | "FILE_TOO_LARGE"
    | "AI_INVALID_OUTPUT"
    | "AI_UNAVAILABLE"
    | "INTERNAL";
  message: string; // legible para el usuario, en español
  details?: Record<string, unknown>;
}
```

```python
class ApiError(BaseModel):
    code: Literal["VALIDATION_ERROR","UNAUTHORIZED","FORBIDDEN","NOT_FOUND","NO_TEACHER_MATERIAL",
                  "UNSUPPORTED_FILE","FILE_TOO_LARGE","AI_INVALID_OUTPUT","AI_UNAVAILABLE","INTERNAL"]
    message: str
    details: dict[str, Any] | None = None
```

Códigos HTTP: `400/422` validación, `401` sin sesión o token inválido, `403` rol o aula incorrectos, `404`, `413` archivo grande, `502` salida de IA inválida, `503` IA no disponible.

Tipos compartidos:

```ts
export type Modality = "visual" | "reading" | "auditory";
export type Role = "teacher" | "student";
export interface Grounding {
  source_id: string;
  topic_id: string;
  quote: string;
} // quote ≤ 200 caracteres
```

```python
Modality = Literal["visual", "reading", "auditory"]
class Grounding(BaseModel):
    source_id: UUID
    topic_id: UUID
    quote: str = Field(max_length=200)
```

---

## 1. Tablas de PostgreSQL (Foundathyon)

Base de datos: PostgreSQL de Foundathyon (`DATABASE_URL`, solo en `backend/`). Esquema completo en `supabase/migrations/0001_core_schema.sql` (todo lo de esta sección salvo las tres últimas tablas) y `0002_adaptive_engine.sql`. La carpeta se llama `supabase/` por historia: las migraciones se aplican a Foundathyon (ver `supabase/README.md`).

Modelo de acceso:

- No hay Row Level Security, ni roles `anon`/`authenticated`, ni PostgREST. Ningún cliente se conecta a la base: el backend es el único con `DATABASE_URL`, y la autorización vive en su código (rol, `teacher_id` / `student_id` y pertenencia al aula).
- `profiles.id` es el UUID que entrega Foundathyon Auth. No hay `auth.users` ni claves foráneas hacia el esquema de autenticación.
- Todo usuario nuevo nace `student`. Lo crea el backend al validar la primera sesión (ver §0). El rol no se toma de lo que envía el cliente. Un docente se asciende con `UPDATE public.profiles SET role = 'teacher' WHERE id = '<uuid>'` ejecutado por un administrador (ver `supabase/README.md`).
- El cliente solo puede cambiar, a través del backend: su `profiles` (`full_name`, `interests`, `onboarding_completed`), y, siendo docente dueño, sus `classrooms` y `syllabus_topics` (sin `invite_code` ni `material_text`). Todo lo demás lo escribe el backend como resultado de una acción del alumno o del docente.
- `syllabus_topics.material_text` nunca sale hacia alumnos.
- Funciones SQL (secciones "Funciones SQL" al final de este apartado): reciben el UUID del usuario desde el backend, que lo extrae del token validado.
### `profiles`

| Columna                | Tipo        | Notas                                                                                                                                                                         |
| ---------------------- | ----------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                   | uuid PK     | UUID del usuario en Foundathyon Auth; lo inserta el backend en el primer acceso                                                                                                                                                             |
| `role`                 | text        | `teacher` \| `student`                                                                                                                                                        |
| `full_name`            | text        |                                                                                                                                                                               |
| `interests`            | jsonb       | `{ likes: string[], hobbies: string[], daily_activities: string[], aspirations: string[], preferred_modality: "visual"\|"reading"\|"auditory", improvement_areas: string[] }` |
| `onboarding_completed` | boolean     | default false                                                                                                                                                                 |
| `created_at`           | timestamptz |                                                                                                                                                                               |

### `classrooms`

| Columna                          | Tipo               | Notas                                                                            |
| -------------------------------- | ------------------ | -------------------------------------------------------------------------------- |
| `id`                             | uuid PK            |                                                                                  |
| `teacher_id`                     | uuid FK `profiles` |                                                                                  |
| `name`, `subject`, `grade_group` | text               |                                                                                  |
| `subject_area`                   | text               | `math` \| `reading` \| `science`. Agrupa los temas del aula en la vista Progreso |
| `invite_code`                    | text UNIQUE        | 6 caracteres                                                                     |
| `created_at`                     | timestamptz        |                                                                                  |

### `classroom_members`

| Columna        | Tipo               | Notas                                |
| -------------- | ------------------ | ------------------------------------ |
| `classroom_id` | uuid FK            | PK compuesta con `student_id`        |
| `student_id`   | uuid FK `profiles` |                                      |
| `joined_at`    | timestamptz        |                                      |
| `bonus_points` | int                | default 0, otorgados por el profesor |

### `syllabus_topics`

| Columna          | Tipo    | Notas                                                    |
| ---------------- | ------- | -------------------------------------------------------- |
| `id`             | uuid PK |                                                          |
| `classroom_id`   | uuid FK |                                                          |
| `title`          | text    |                                                          |
| `kind`           | text    | `cycle` \| `prerequisite`                                |
| `scheduled_date` | date    | calendario editable; null si aún no se agenda                                      |
| `status`         | text    | `pending` \| `taught` \| `review`                        |
| `position`       | int     | orden                                                    |
| `material_text`  | text    | texto extraído (PDF/PPTX/notas), base de la Regla de Oro |
| `material_files` | jsonb   | `[{ id, storage_path, filename, mime, chars }]`          |

### `student_diagnostics`

| Columna                      | Tipo        | Notas                                                                                                                                                            |
| ---------------------------- | ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                         | uuid PK     |                                                                                                                                                                  |
| `student_id`, `classroom_id` | uuid FK     |                                                                                                                                                                  |
| `type`                       | text        | `prior_knowledge` \| `mental_math`                                                                                                                               |
| `score`                      | numeric     | 0–100                                                                                                                                                            |
| `detail`                     | jsonb       | por tema o por nivel (exactitud, tiempos). Si `type = mental_math`: `{ correct: int, total: int, avg_response_ms: int, max_level: int, per_level: LevelStat[] }` |
| `integrity_events`           | jsonb       | `[{ type: "visibilitychange"\|"blur"\|"copy"\|"screenshot_key", at: string }]`                                                                                   |
| `invalidated`                | boolean     |                                                                                                                                                                  |
| `created_at`                 | timestamptz |                                                                                                                                                                  |

### `reading_sessions`

| Columna                                  | Tipo            | Notas                                                                                                          |
| ---------------------------------------- | --------------- | -------------------------------------------------------------------------------------------------------------- |
| `id`                                     | uuid PK         |                                                                                                                |
| `student_id`, `classroom_id`, `topic_id` | uuid FK         |                                                                                                                |
| `mode`                                   | text            | `comprehension` \| `cloze`                                                                                     |
| `text`                                   | text            | lectura generada                                                                                               |
| `questions`                              | jsonb           | preguntas o huecos                                                                                             |
| `answers`                                | jsonb           | respuestas del alumno                                                                                          |
| `audio_attempts`                         | jsonb           | `[{ attempt, storage_path, score, errors, at }]`                                                               |
| `best_audio_score`                       | numeric         |                                                                                                                |
| `comprehension_score`                    | numeric \| null | 0–100, porcentaje de aciertos en las preguntas o los huecos. Null hasta que el alumno comprueba sus respuestas |
| `created_at`                             | timestamptz     |                                                                                                                |

### `math_game_scores`

| Columna                      | Tipo        | Notas                                                     |
| ---------------------------- | ----------- | --------------------------------------------------------- |
| `id`                         | uuid PK     |                                                           |
| `classroom_id`, `student_id` | uuid FK     |                                                           |
| `game_id`                    | uuid        | partida                                                   |
| `points`                     | int         |                                                           |
| `correct`, `total`           | int         |                                                           |
| `duration_ms`                | int         |                                                           |
| `created_at`                 | timestamptz | Índice `(classroom_id, created_at desc)`. Único `(student_id, game_id)`: una partida no se registra dos veces |

### `quick_games`

Partida del juego rápido (migración `0003_quick_game.sql`). `GET /api/math/quick-game` la crea con las preguntas y la respuesta correcta de cada una; `.../answer` va añadiendo `answers`; `.../submit` fija `submitted_at` y escribe el puntaje en `math_game_scores` con `game_id = quick_games.id`.

```ts
export interface QuickGameRow {
  id: string;
  classroom_id: string;
  student_id: string;
  duration_seconds: number;
  questions: { id: string; prompt: string; options: [string, string]; correct_index: 0 | 1; source: string }[];
  answers: { question_id: string; choice_index: 0 | 1; response_ms: number; at: string }[];
  created_at: string;
  submitted_at: string | null;
}
```

### `feyn_sessions`

| Columna                                  | Tipo        | Notas                                                 |
| ---------------------------------------- | ----------- | ----------------------------------------------------- |
| `id`                                     | uuid PK     |                                                       |
| `student_id`, `classroom_id`, `topic_id` | uuid FK     |                                                       |
| `messages`                               | jsonb       | `[{ role: "student"\|"feyn", text, at, grounding? }]` |
| `struggles`                              | text[]      | dificultades que indicó el alumno                     |
| `mastered`                               | boolean     |                                                       |
| `coverage`                               | numeric     | 0–1, conceptos clave cubiertos                        |
| `updated_at`                             | timestamptz |                                                       |

### `lesson_events`

Qué formato de explicación funciona para cada alumno. Alimenta los puntos de inflexión y el reporte.

| Columna      | Tipo        | Notas                                         |
| ------------ | ----------- | --------------------------------------------- |
| `id`         | uuid PK     |                                               |
| `student_id` | uuid FK     |                                               |
| `topic_id`   | uuid FK     |                                               |
| `modality`   | text        | `visual` \| `reading` \| `auditory`           |
| `understood` | boolean     | null si el alumno aún no responde             |
| `created_at` | timestamptz |                                               |
### `topic_score_events`

Historial de dominio por tema. Alimenta las series de la vista Progreso (`ProgressTopic.trend`).

| Columna                  | Tipo        | Notas                                                                       |
| ------------------------ | ----------- | --------------------------------------------------------------------------- |
| `id`                     | uuid PK     |                                                                             |
| `student_id`, `topic_id` | uuid FK     |                                                                             |
| `score`                  | numeric     | 0–100                                                                       |
| `source`                 | text        | `diagnostic` \| `reading` \| `quiz` \| `feyn` \| `lesson`                   |
| `recorded_at`            | timestamptz | El primer evento `diagnostic` de cada tema es la línea base del diagnóstico |

### `activity_days`

Un registro por día en que el alumno completó alguna actividad. La racha se calcula con ellos.

| Columna      | Tipo    | Notas                  |
| ------------ | ------- | ---------------------- |
| `student_id` | uuid FK | PK compuesta con `day` |
| `day`        | date    |                        |


### `bonus_point_events`

Auditoría de los puntos extra que otorga el profesor (requisito A5). La suma vigente está en `classroom_members.bonus_points`.

| Columna                      | Tipo        | Notas                          |
| ---------------------------- | ----------- | ------------------------------ |
| `id`                         | uuid PK     |                                |
| `classroom_id`, `student_id` | uuid FK     |                                |
| `teacher_id`                 | uuid FK     | Quien otorga los puntos        |
| `points`                     | int         | Entre 1 y 50                   |
| `reason`                     | text        | Máximo 140 caracteres          |
| `created_at`                 | timestamptz |                                |

### `remedial_sets`

Series de nivelación sin límite de tiempo. El backend las genera por alumno a partir de los temas previos con rezago.

| Columna                      | Tipo        | Notas                                                                        |
| ---------------------------- | ----------- | ---------------------------------------------------------------------------- |
| `id`                         | uuid PK     |                                                                              |
| `student_id`, `classroom_id` | uuid FK     |                                                                              |
| `topic_id`                   | uuid FK     | Tema previo (`syllabus_topics.kind = prerequisite`) que se refuerza          |
| `title`                      | text        |                                                                              |
| `exercises`                  | jsonb       | `RemedialExercise[]` (§2.14)                                                 |
| `best_first_try_pct`         | numeric     | 0–100, mejor resultado de aciertos a la primera. Es el progreso de la tarjeta |
| `attempts`                   | int         | default 0                                                                    |
| `updated_at`                 | timestamptz |                                                                              |

### `strategies`

Estrategias que el docente aplicó, para los puntos de inflexión del reporte (§2.8). Escribe el backend.

| Columna        | Tipo        | Notas                                       |
| -------------- | ----------- | ------------------------------------------- |
| `id`           | uuid PK     |                                             |
| `classroom_id` | uuid FK     |                                             |
| `topic_id`     | uuid FK null | `syllabus_topics.id`. `on delete set null` |
| `description`  | text        |                                             |
| `applied_at`   | timestamptz | Por defecto, ahora                          |

### `student_abilities`

Habilidad θ del alumno por dominio PISA. La puntuación y el nivel PISA se derivan de `theta` (§2.17), no se guardan. Escribe solo el backend.

| Columna           | Tipo         | Notas                                                    |
| ----------------- | ------------ | -------------------------------------------------------- |
| `student_id`      | uuid FK PK   | `profiles.id`                                            |
| `domain_id`       | text PK      | `MATH` \| `READ` \| `SCIE` \| `COMP`                      |
| `theta`           | numeric(6,4) | Logits, entre -3.5 y 3.5. Por defecto 0                  |
| `items_completed` | int          | Intentos válidos (sin adivinación rápida). Frena el paso |
| `updated_at`      | timestamptz  |                                                          |

### `student_socioemotional`

Índices WLE (media 0, desviación 1; acotados a ±3) y banderas de adaptación de la interfaz. Una fila por alumno. Escribe solo el backend.

| Columna                   | Tipo         | Notas                                         |
| ------------------------- | ------------ | --------------------------------------------- |
| `student_id`              | uuid PK FK   | `profiles.id`                                 |
| `anxiety_index`           | numeric(5,3) | `ANXMAT`                                      |
| `self_efficacy_index`     | numeric(5,3) | `SELFEFF`                                     |
| `perseverance_index`      | numeric(5,3) | `PERSEV`                                      |
| `metacognition_index`     | numeric(5,3) | `METAGOD`                                     |
| `hide_timers`             | boolean      | `anxiety_index >= 0.75`                       |
| `auto_enable_scaffolding` | boolean      | `self_efficacy_index <= -0.60`                |
| `updated_at`              | timestamptz  |                                               |

### `game_attempts`

Una fila por partida de Retos que mide al alumno. Incluye las partidas descartadas por adivinación rápida.

| Columna                    | Tipo         | Notas                                                                              |
| -------------------------- | ------------ | ---------------------------------------------------------------------------------- |
| `id`                       | uuid PK      |                                                                                    |
| `student_id`               | uuid FK      | `profiles.id`                                                                      |
| `game_id`                  | text         | `batalla` \| `calculo` \| `sudoku` \| `quince` \| `buscaminas` \| `tangram` \| `tetris` \| `memorama` |
| `domain_id`, `process_id`  | text         | Dominio y proceso PISA del juego (mapa en `docs/ADAPTIVE_ENGINE.md`)               |
| `level`                    | text null    | Nivel jugado (`facil` \| `medio` \| `dificil`) si el juego los tiene                |
| `completed`                | boolean      | Ganó o terminó la partida                                                          |
| `beta`                     | numeric(6,4) | Dificultad del intento en logits                                                   |
| `score_ratio`              | numeric(5,4) | 0–1, calculado por el servidor                                                     |
| `is_rapid_guess`           | boolean      | Si es `true`, θ no cambió                                                          |
| `theta_before`, `theta_after` | numeric(6,4) |                                                                                 |
| `general_metrics`          | jsonb        | `GeneralMetrics` (§2.17)                                                           |
| `game_metrics`             | jsonb        | Métricas propias del juego                                                         |
| `events`                   | jsonb        | `TelemetryEvent[]`                                                                 |
| `created_at`               | timestamptz  | Índice `(student_id, created_at desc)`                                             |

Las tres tablas las lee y las escribe solo el backend. Un alumno recibe únicamente sus propias filas (`student_id` = el del token). El docente no las lee. Migración: `supabase/migrations/0002_adaptive_engine.sql`.

### Funciones SQL

Las funciones reciben el UUID del usuario como parámetro porque la base no conoce la sesión. El backend lo extrae del token de Foundathyon ya validado. Nunca lo envía el cliente.

| Función | Descripción |
| --- | --- |
| `public.generate_invite_code() returns text` | Genera un código de 6 caracteres (A-Z y 2-9, sin I, O, 0 ni 1) que no existe todavía. Un trigger `BEFORE INSERT` en `classrooms` lo asigna a `invite_code`, y el cliente no lo elige. |
| `public.regenerate_invite_code(p_classroom_id uuid, p_teacher_id uuid) returns text` | Genera un código nuevo para el aula si `teacher_id = p_teacher_id` y lo devuelve. El anterior deja de funcionar. Si el aula no es del docente, lanza `FORBIDDEN` (`42501`). |
| `public.join_classroom(p_code text, p_student_id uuid) returns uuid` | Solo para alumnos: ignora mayúsculas y espacios del código, agrega a `p_student_id` como miembro (`ON CONFLICT DO NOTHING`) y devuelve el `classroom_id`. Errores: `FORBIDDEN` (`42501`) si el usuario no es alumno y `NOT_FOUND` (`P0002`) si el código no existe. |
| `public.touch_updated_at()` | Trigger que actualiza `updated_at` en `feyn_sessions`, `remedial_sets`, `student_abilities` y `student_socioemotional`. |

El backend traduce `42501` a `403 FORBIDDEN` y `P0002` a `404 NOT_FOUND`.

### Almacenamiento (Supabase Storage)

Supabase se usa únicamente como almacenamiento de archivos privados. No guarda datos de la aplicación ni autentica usuarios.

| Bucket          | Contenido                          | Tipos MIME                                                                                     | Límite |
| --------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------- | ------ |
| `materials`     | Material del docente por tema      | `application/pdf`, `application/vnd.openxmlformats-officedocument.presentationml.presentation` | 20 MB  |
| `reading-audio` | Grabaciones de lectura en voz alta | `audio/webm`, `audio/ogg`, `audio/mp4`, `audio/wav`                                            | 10 MB  |

- Los dos buckets son privados y no tienen políticas para el cliente. El frontend no sube ni descarga nada directamente de Supabase.
- El backend sube los binarios y genera URLs firmadas de corta duración con `SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY`. La ruta queda en `syllabus_topics.material_files[].storage_path` o en `reading_sessions.audio_attempts[].storage_path`.
- El audio solo lo ven el propio alumno y su docente, con URLs firmadas que emite el backend tras verificar el aula.
---

## 2. Endpoints

### 2.1 `POST /api/materials/upload` (rol: `teacher`)

`multipart/form-data`: `file` (PDF o PPTX, máx. 20 MB), `topic_id` (uuid). El backend sube el archivo al bucket privado `materials` de Supabase Storage, extrae el texto (`pypdf` / `python-pptx`) y lo añade a `syllabus_topics.material_text`. El frontend nunca habla con Supabase.

```ts
export interface UploadMaterialResponse {
  material_id: string;
  topic_id: string;
  filename: string;
  mime:
    | "application/pdf"
    | "application/vnd.openxmlformats-officedocument.presentationml.presentation";
  extracted_chars: number;
  page_count: number; // páginas o diapositivas
  preview: string; // primeros 300 caracteres
  warnings: string[]; // p. ej. "Diapositivas 4 y 5 sin texto"
}
```

```python
class UploadMaterialResponse(BaseModel):
    material_id: UUID
    topic_id: UUID
    filename: str
    mime: str
    extracted_chars: int
    page_count: int
    preview: str = Field(max_length=300)
    warnings: list[str] = []
```

Errores: `UNSUPPORTED_FILE`, `FILE_TOO_LARGE` (413), `FORBIDDEN`, `NOT_FOUND`.

### 2.2 `POST /api/lessons/adapt` (rol: `student`)

Genera la explicación de un tema con los gustos del alumno y la modalidad pedida. Usa solo `material_text` del tema.

```ts
export interface AdaptLessonRequest {
  classroom_id: string;
  topic_id: string;
  modality: Modality;
  previous_modality?: Modality; // se llena al pulsar "Explicar de otra forma"
}
export interface LessonBlock {
  heading: string;
  body: string; // texto en markdown simple
  visual_description?: string; // modalidad visual: qué dibujar o mostrar
}
export interface AdaptLessonResponse {
  topic_id: string;
  modality: Modality;
  title: string;
  blocks: LessonBlock[];
  narration_script?: string; // modalidad auditiva
  mnemonic_song?: string; // modalidad auditiva
  interests_used: string[]; // gustos que se usaron en los ejemplos
  grounding: Grounding[]; // mínimo 1
}
```

```python
class AdaptLessonRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    modality: Modality
    previous_modality: Modality | None = None

class LessonBlock(BaseModel):
    heading: str
    body: str
    visual_description: str | None = None

class AdaptLessonResponse(BaseModel):
    topic_id: UUID
    modality: Modality
    title: str
    blocks: list[LessonBlock] = Field(min_length=1)
    narration_script: str | None = None
    mnemonic_song: str | None = None
    interests_used: list[str]
    grounding: list[Grounding] = Field(min_length=1)
```

Errores: `NO_TEACHER_MATERIAL` (422), `AI_INVALID_OUTPUT` (502), `AI_UNAVAILABLE` (503), `FORBIDDEN` (no es miembro del aula), `NOT_FOUND`.

Implementación: el backend lee el material y los gustos (`profiles.interests`: `likes` y `hobbies`) de la base, no del cliente. Gemini devuelve además citas textuales y el servidor solo conserva las que aparecen literalmente en `material_text` (`grounding`). Sin ninguna cita verificable responde `AI_INVALID_OUTPUT`. `interests_used` solo incluye gustos que el alumno declaró.

### 2.3 `POST /api/reading/generate` (rol: `student`)

```ts
export type ReadingMode = "comprehension" | "cloze";
export interface GenerateReadingRequest {
  classroom_id: string;
  topic_id: string;
  mode: ReadingMode;
  difficulty?: 1 | 2 | 3 | 4 | 5; // por defecto, el nivel del último diagnóstico
}
export interface ComprehensionQuestion {
  id: string;
  question: string;
  options: string[]; // 3 o 4 opciones
  correct_index: number;
}
export interface ClozeBlank {
  id: string;
  position: number; // índice de la palabra en `text`
  answer: string;
  options?: string[];
}
export interface GenerateReadingResponse {
  reading_session_id: string;
  mode: ReadingMode;
  title: string;
  text: string; // para el modo cloze, las palabras ocultas aparecen como "____"
  word_count: number;
  questions?: ComprehensionQuestion[]; // solo mode = "comprehension"
  blanks?: ClozeBlank[]; // solo mode = "cloze"
  interests_used: string[];
  grounding: Grounding[];
}
```

```python
ReadingMode = Literal["comprehension", "cloze"]

class GenerateReadingRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    mode: ReadingMode
    difficulty: int | None = Field(default=None, ge=1, le=5)

class ComprehensionQuestion(BaseModel):
    id: str
    question: str
    options: list[str] = Field(min_length=3, max_length=4)
    correct_index: int

class ClozeBlank(BaseModel):
    id: str
    position: int
    answer: str
    options: list[str] | None = None

class GenerateReadingResponse(BaseModel):
    reading_session_id: UUID
    mode: ReadingMode
    title: str
    text: str
    word_count: int
    questions: list[ComprehensionQuestion] | None = None
    blanks: list[ClozeBlank] | None = None
    interests_used: list[str]
    grounding: list[Grounding]
```

Nota: `correct_index` y `answer` viajan al cliente porque la corrección de este modo es local. Si se quiere evitar que el alumno los lea, moverlos a un endpoint de verificación en Fase 2.

### 2.4 `POST /api/reading/evaluate-audio` (rol: `student`)

`multipart/form-data`: `audio` (`audio/webm`, `audio/ogg`, `audio/mp4` o `audio/wav`; máx. 10 MB y 3 min), `reading_session_id` (uuid), `attempt` (int ≥ 1). El backend guarda el audio en el bucket privado `reading-audio` de Supabase Storage.

```ts
export type AudioErrorType =
  | "omitted"
  | "mispronounced"
  | "inserted"
  | "punctuation";
export interface AudioError {
  type: AudioErrorType;
  word: string;
  expected?: string;
  position: number; // índice de la palabra en el texto
  suggestion: string;
}
export interface EvaluateAudioResponse {
  reading_session_id: string;
  attempt: number;
  read_the_text: boolean; // false si el audio no corresponde a la lectura
  score: number; // 0-100
  diction_score: number; // 0-100
  punctuation_score: number; // 0-100
  completeness: number; // 0-1, proporción del texto leída
  errors: AudioError[];
  feedback: string; // consejo breve de Feyn
  best_score: number;
  improved: boolean; // frente al mejor intento previo
}
```

```python
AudioErrorType = Literal["omitted", "mispronounced", "inserted", "punctuation"]

class AudioError(BaseModel):
    type: AudioErrorType
    word: str
    expected: str | None = None
    position: int
    suggestion: str

class EvaluateAudioResponse(BaseModel):
    reading_session_id: UUID
    attempt: int
    read_the_text: bool
    score: float = Field(ge=0, le=100)
    diction_score: float = Field(ge=0, le=100)
    punctuation_score: float = Field(ge=0, le=100)
    completeness: float = Field(ge=0, le=1)
    errors: list[AudioError]
    feedback: str
    best_score: float
    improved: bool
```

### 2.5 `POST /api/feyn/chat` (rol: `student`)

Un turno de la Técnica Feynman. El backend carga la sesión, el material del tema, y pide a Gemini que compare la explicación del alumno con los apuntes.

```ts
export interface FeynChatRequest {
  classroom_id: string;
  topic_id: string;
  session_id?: string; // vacío en el primer turno
  message: string; // máx. 2000 caracteres
  struggles?: string[]; // lo que el alumno dice que se le dificulta
}
export type FeynIntent =
  | "ask_to_explain" // pide que explique el tema
  | "feigned_doubt" // finge no entender una parte
  | "guiding_question" // pregunta guía
  | "mastered" // dominio demostrado
  | "off_topic"; // fuera del temario
export interface FeynChatResponse {
  session_id: string;
  reply: string;
  intent: FeynIntent;
  covered_concepts: string[];
  missing_concepts: string[];
  coverage: number; // 0-1
  mastered: boolean;
  grounding: Grounding[]; // vacío solo si intent = "off_topic"
}
```

```python
FeynIntent = Literal["ask_to_explain","feigned_doubt","guiding_question","mastered","off_topic"]

class FeynChatRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    session_id: UUID | None = None
    message: str = Field(max_length=2000)
    struggles: list[str] | None = None

class FeynChatResponse(BaseModel):
    session_id: UUID
    reply: str
    intent: FeynIntent
    covered_concepts: list[str]
    missing_concepts: list[str]
    coverage: float = Field(ge=0, le=1)
    mastered: bool
    grounding: list[Grounding]
```

`mastered` pasa a `true` cuando `coverage ≥ 0.85` y `missing_concepts` está vacío.

#### 2.5.1 Versión implementada hoy (MVP)

El backend (`backend/app/routers/feyn.py`, `backend/app/schemas/feyn.py`) implementa una versión reducida de este endpoint. El frontend (`services/feynApi.ts`) usa esta forma hasta que se complete la versión de §2.5. Exige sesión de `student` y membresía del aula. El material lo lee el backend de `syllabus_topics.material_text` con `topic_id`: el cliente ya no lo envía.

```ts
export interface FeynChatMvpRequest {
  classroom_id: string;
  topic_id: string;
  student_explanation: string; // explicación acumulada del alumno (máx. 8000 caracteres)
}
export interface FeynChatMvpResponse {
  reply: string; // respuesta socrática de Feyn
  mastery_score: string; // entero de 0 a 100 como texto, por ejemplo "72"
  missing_concepts: string[]; // conceptos del profesor que faltó explicar
}
```

```python
class FeynChatRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    student_explanation: str = Field(min_length=1, max_length=8000)
class FeynChatResponse(BaseModel):
    reply: str
    mastery_score: str
    missing_concepts: list[str]
```

Errores: `FORBIDDEN` (no es miembro del aula), `NOT_FOUND`, `NO_TEACHER_MATERIAL` (422, el tema no tiene texto), `AI_UNAVAILABLE` (503).

Diferencias con §2.5, a resolver antes de producción:
- No hay sesión (`session_id`) ni historial: cada llamada evalúa solo `student_explanation`. El cliente envía la explicación acumulada del alumno para que `missing_concepts` refleje toda la conversación.
- La respuesta no trae `grounding`, `intent`, `coverage` ni `mastered`. El cliente toma `mastered` como `mastery_score ≥ 85` y `missing_concepts` vacío.
- `mastery_score` viaja como texto. En la versión final será un número (`coverage` de 0 a 1).

### 2.6 `POST /api/math/mental-test` (rol: `student`)

Dos usos con el mismo endpoint, según `action`.

```ts
export type MathOperation = "addition"; // ampliable: "subtraction" | "multiplication" | "division"

export type MentalTestRequest =
  | { action: "start"; classroom_id: string; operation: MathOperation }
  | {
      action: "answer";
      test_id: string;
      question_id: string;
      answer: number;
      response_ms: number;
    }
  | { action: "finish"; test_id: string };

export interface MentalQuestion {
  id: string;
  level: number; // 1..N, la dificultad sube
  prompt: string; // "17 + 8"
  time_limit_ms: number; // baja con el nivel
}
export interface MentalTestStartResponse {
  test_id: string;
  first_question: MentalQuestion;
}
export interface MentalTestAnswerResponse {
  correct: boolean;
  correct_answer: number;
  next_question: MentalQuestion | null; // null al terminar
}
export interface MentalTestResult {
  test_id: string;
  score: number; // 0-100
  accuracy: number; // 0-1
  avg_response_ms: number;
  max_level_reached: number;
  per_level: {
    level: number;
    correct: number;
    total: number;
    avg_ms: number;
  }[];
  tips: string[];
  everyday_examples: string[]; // ejemplos cotidianos
}
```

```python
class MentalQuestion(BaseModel):
    id: str
    level: int
    prompt: str
    time_limit_ms: int

class MentalTestResult(BaseModel):
    test_id: UUID
    score: float = Field(ge=0, le=100)
    accuracy: float = Field(ge=0, le=1)
    avg_response_ms: int
    max_level_reached: int
    per_level: list[LevelStat]
    tips: list[str]
    everyday_examples: list[str]
```

Respuestas: `start` → `MentalTestStartResponse`, `answer` → `MentalTestAnswerResponse`, `finish` → `MentalTestResult`. La corrección se hace en el servidor. Las preguntas se generan por reglas (sin IA). Gemini solo redacta `tips` y `everyday_examples`.

### 2.7 Juego rápido (rol: `student` miembro del aula)

Tres llamadas. El servidor guarda cada partida en `quick_games` con la respuesta correcta de cada pregunta y **nunca la envía al cliente**: la corrección y el puntaje son del servidor.

**`GET /api/math/quick-game`**: query `classroom_id` (uuid) y `count` (int, por defecto 20, de 1 a 50).

```ts
export interface QuickGameQuestion {
  id: string;
  prompt: string;
  options: [string, string]; // exactamente 2 opciones
  source: "basic_operation" | "class_topic";
}
export interface QuickGameResponse {
  game_id: string;
  duration_seconds: number; // reloj de la partida (45)
  questions: QuickGameQuestion[];
}
```

- `basic_operation`: sumas, restas y multiplicaciones generadas por reglas (proceso PISA `MATH_EMPLOY`).
- `class_topic`: una de cada cuatro preguntas. Gemini las redacta a partir de `material_text` de un tema del ciclo y el servidor solo conserva las que traen una cita literal del material (Regla de Oro). Se guardan en memoria por tema: la primera partida de un tema puede tardar unos segundos. Si el aula no tiene material o Gemini falla, la partida usa solo operaciones básicas.

**`POST /api/math/quick-game/{game_id}/answer`**: confirma una respuesta. Cada pregunta se contesta una sola vez y solo dentro del tiempo de la partida (más 5 s de margen).

```ts
export interface QuickGameAnswerRequest {
  question_id: string;
  choice_index: 0 | 1;
  response_ms: number; // tiempo que tardó el alumno, medido en el cliente
}
export interface QuickGameAnswerResponse {
  correct: boolean;
}
```

El tiempo que se guarda es `max(response_ms, 250, tiempo real desde la respuesta anterior − 1500 ms)`: un cliente falso no puede declarar menos tiempo del que pasó.

**`POST /api/math/quick-game/submit`**: cierra la partida.

```ts
export interface SubmitQuickGameRequest {
  game_id: string; // los puntos salen de las respuestas que el servidor ya guardó
}
export interface SubmitQuickGameResponse {
  points: number;
  correct: number;
  total: number; // preguntas respondidas
  rank: number; // posición actual en el aula
}
```

Puntos por acierto: `(100 + round(50 · max(0, 1 − ms/5000))) · multiplicador`, con multiplicador `min(3, 1 + 0.5 · floor(combo/3))` y `combo` incluyendo el acierto actual. Un fallo reinicia el combo. Inserta en `math_game_scores` con `game_id` igual al de `quick_games`; cerrar dos veces devuelve el mismo puntaje sin duplicarlo.

Errores: `FORBIDDEN` (no es miembro del aula), `NOT_FOUND` (partida inexistente o de otro alumno), `VALIDATION_ERROR` (422: pregunta ajena, repetida o partida terminada). El ranking no sale de estas llamadas: el cliente lo consulta con `GET /api/math/leaderboard` (§2.11).

### 2.8 `GET /api/reports/classroom/{id}` (rol: `teacher`, dueño del aula)

```ts
export interface TopicPerformance {
  topic_id: string;
  title: string;
  avg_score: number; // 0-100
  students_below_threshold: number;
  trend: { date: string; avg_score: number }[];
}
export interface InflectionPoint {
  strategy_id: string;
  applied_at: string;
  description: string;
  avg_before: number;
  avg_after: number;
  delta: number; // avg_after - avg_before
  topic_id?: string;
}
export interface GroupReference {
  framework: "PISA"; // referencia aproximada, no es una evaluación oficial
  group_level: ReferenceLevel; // §2.10, calculado con `overall_avg`
  target_level: number; // nivel meta del ciclo, por defecto 4
  target_min_score: number; // puntaje mínimo de ese nivel (60 para el nivel 4)
}
export interface ClassroomReport {
  classroom_id: string;
  generated_at: string;
  student_count: number;
  overall_avg: number;
  topics: TopicPerformance[];
  hardest_topics: TopicPerformance[]; // top 3 con menor promedio
  easiest_topics: TopicPerformance[]; // top 3 con mayor promedio
  at_risk_students: {
    student_id: string;
    full_name: string;
    reasons: string[];
  }[];
  recommendations: { topic_id: string; text: string }[];
  inflection_points: InflectionPoint[];
  integrity_flags: number; // diagnósticos con eventos anti-trampa
  reference: GroupReference;
}
```

```python
class TopicPerformance(BaseModel):
    topic_id: UUID
    title: str
    avg_score: float
    students_below_threshold: int
    trend: list[TrendPoint]

class InflectionPoint(BaseModel):
    strategy_id: UUID
    applied_at: datetime
    description: str
    avg_before: float
    avg_after: float
    delta: float
    topic_id: UUID | None = None

class GroupReference(BaseModel):
    framework: Literal["PISA"]
    group_level: ReferenceLevel
    target_level: int = 4
    target_min_score: float = 60

class ClassroomReport(BaseModel):
    classroom_id: UUID
    generated_at: datetime
    student_count: int
    overall_avg: float
    topics: list[TopicPerformance]
    hardest_topics: list[TopicPerformance]
    easiest_topics: list[TopicPerformance]
    at_risk_students: list[AtRiskStudent]
    recommendations: list[Recommendation]
    inflection_points: list[InflectionPoint]
    integrity_flags: int
    reference: GroupReference
```

`reference.group_level` usa la misma regla de §2.10 aplicada a `overall_avg`. `target_min_score` es el límite inferior del `target_level` según esa regla.

Cómo se calcula (`backend/app/services/report_service.py`, sin IA):
- **Datos:** solo `topic_score_events` de alumnos que siguen en el aula. El puntaje de un alumno en un tema es su último evento. Un tema sin eventos no aparece en `topics`; un aula sin eventos devuelve `topics: []` y el cliente muestra "sin datos".
- `topics[].avg_score`: promedio de esos últimos puntajes. `students_below_threshold`: alumnos con menos de 60 %. `trend`: promedio del grupo al cierre de cada día con eventos. `overall_avg`: promedio de los `avg_score` de los temas, o 0 si no hay datos.
- `at_risk_students`: alumnos con al menos una razón (máximo 3): menos de 60 % en un tema del ciclo, rezago en un tema previo, diagnóstico invalidado, o sin actividad en `activity_days` en 7 días (el conteo parte de `joined_at` si nunca tuvo actividad).
- `recommendations`: plantillas con los datos del grupo, para los temas con promedio bajo 60 % (los previos piden nivelación, los del ciclo repaso). No usan IA ni añaden contenido del curso.
- `inflection_points`: por cada estrategia ya madura (pasaron 14 días), `avg_before` es el promedio del tema (o de todos los temas si no tiene `topic_id`) el día de `applied_at` y `avg_after` el de 14 días después. Solo se emite si `|delta| ≥ 10`.
- `integrity_flags`: diagnósticos con eventos anti-trampa (`integrity_events` no vacío).
- `reference.group_level`: nivel por promedio (<30 → 1, 30 a 44 → 2, 45 a 59 → 3, 60 a 79 → 4, 80 a 89 → 5, 90 o más → 6), con etiqueta y descripción de `pisa_scale._LEVELS`. `target_min_score` sale de la misma tabla.

`POST .../strategies` devuelve 201. Errores: `FORBIDDEN` (no es el docente dueño), `NOT_FOUND` (el tema no es del aula), `VALIDATION_ERROR` (descripción vacía o fecha más de un día en el futuro).

Para registrar estrategias (punto de inflexión): `POST /api/reports/classroom/{id}/strategies` con `{ description: string; applied_at: string; topic_id?: string }` → `{ strategy_id: string }`. El backend la guarda en la tabla `strategies` (§1) y solo la acepta del docente dueño del aula.

### 2.9 `GET /api/reports/student/{id}` (rol: `teacher` dueño del aula, o el propio `student`)

Query: `classroom_id` (uuid).

```ts
export interface StudentReport {
  student_id: string;
  classroom_id: string;
  full_name: string;
  generated_at: string;
  interests_summary: string[];
  diagnostics: {
    prior_knowledge_score: number | null;
    mental_math_score: number | null;
    gaps: { topic_id: string; title: string }[]; // temas previos con rezago
    invalidated_attempts: number;
  };
  topics: {
    topic_id: string;
    title: string;
    score: number;
    trend: { date: string; score: number }[];
  }[];
  reading: {
    sessions: number;
    avg_audio_score: number | null;
    best_audio_score: number | null;
  };
  feyn: {
    sessions: number;
    mastered_topics: string[];
    frequent_struggles: string[];
  };
  quick_game: {
    games: number;
    best_points: number;
    current_rank: number | null;
  };
  inflection_points: InflectionPoint[];
  recommendations: string[];
}
```

```python
class StudentReport(BaseModel):
    student_id: UUID
    classroom_id: UUID
    full_name: str
    generated_at: datetime
    interests_summary: list[str]
    diagnostics: StudentDiagnosticsSummary
    topics: list[StudentTopicScore]
    reading: ReadingSummary
    feyn: FeynSummary
    quick_game: QuickGameSummary
    inflection_points: list[InflectionPoint]
    recommendations: list[str]
```

Implementación: lo ve el docente dueño del aula o el propio alumno (`FORBIDDEN` en otro caso, `NOT_FOUND` si el alumno no es miembro). `diagnostics` y `reading` salen de `student_diagnostics` y `reading_sessions`, que se llenarán cuando existan esos endpoints (hoy vienen vacíos). `quick_game.current_rank` es la posición en el ranking de §2.11. Todavía no hay pantalla en el frontend para este reporte.

### 2.10 `GET /api/progress/me` (rol: `student`)

Datos de la vista **Progreso** del alumno en todas sus aulas. `StudentReport` (§2.9) es por aula y no trae materia, racha, nivel de referencia ni historiales de cálculo mental y lectura. Por eso esta vista usa un endpoint propio. El backend devuelve el ciclo completo y el frontend filtra por periodo.

```ts
export type SubjectArea = "math" | "reading" | "science";

export interface ProgressTopic {
  topic_id: string;
  classroom_id: string;
  title: string;
  subject_area: SubjectArea; // de `classrooms.subject_area`
  score: number; // 0-100, último evento de `topic_score_events`
  trend: { date: string; score: number }[]; // el primer punto es el diagnóstico inicial
  feyn_mastered: boolean; // algún `feyn_sessions.mastered = true` para el tema
}
export interface MentalMathSession {
  id: string;
  date: string; // YYYY-MM-DD
  correct: number;
  total: number;
  avg_response_ms: number;
  max_level: number;
}
export interface ReadingScoreSession {
  id: string;
  date: string;
  comprehension_score: number; // 0-100
  audio_score: number | null; // mejor puntaje de voz de la sesión; null si no grabó
}
export interface ReferenceLevel {
  framework: "PISA"; // referencia aproximada, no es una evaluación oficial
  level: number; // 1..max_level
  max_level: number; // 6
  label: string;
  description: string;
}
export interface TopicRecommendation {
  topic_id: string;
  text: string;
}
export interface StudentProgressResponse {
  student_id: string;
  generated_at: string;
  cycle_start: string; // fecha del primer diagnóstico
  topics: ProgressTopic[];
  inflection_points: InflectionPoint[];
  mental_math_sessions: MentalMathSession[];
  reading_sessions: ReadingScoreSession[];
  streak: { current_days: number; best_days: number };
  reference_level: ReferenceLevel;
  recommendations: TopicRecommendation[];
}
```

```python
import datetime as dt

SubjectArea = Literal["math", "reading", "science"]

class Streak(BaseModel):
    current_days: int
    best_days: int

class ProgressTopic(BaseModel):
    topic_id: UUID
    classroom_id: UUID
    title: str
    subject_area: SubjectArea
    score: float = Field(ge=0, le=100)
    trend: list[TrendPoint]
    feyn_mastered: bool

class MentalMathSession(BaseModel):
    id: UUID
    date: dt.date
    correct: int
    total: int
    avg_response_ms: int
    max_level: int

class ReadingScoreSession(BaseModel):
    id: UUID
    date: dt.date
    comprehension_score: float = Field(ge=0, le=100)
    audio_score: float | None = Field(default=None, ge=0, le=100)

class ReferenceLevel(BaseModel):
    framework: Literal["PISA"]
    level: int = Field(ge=1)
    max_level: int
    label: str
    description: str

class TopicRecommendation(BaseModel):
    topic_id: UUID
    text: str

class StudentProgressResponse(BaseModel):
    student_id: UUID
    generated_at: datetime
    cycle_start: dt.date
    topics: list[ProgressTopic]
    inflection_points: list[InflectionPoint]
    mental_math_sessions: list[MentalMathSession]
    reading_sessions: list[ReadingScoreSession]
    streak: Streak
    reference_level: ReferenceLevel
    recommendations: list[TopicRecommendation]
```

Cómo se calcula cada campo:

- `topics[].trend`: eventos de `topic_score_events` del alumno. `score` es el último. El dominio general del cliente es el promedio de `score`.
- `topics[].subject_area`: viene de `classrooms.subject_area` del aula del tema.
- `mental_math_sessions`: filas de `student_diagnostics` con `type = mental_math` y `invalidated = false`, leyendo `detail`.
- `reading_sessions`: filas de `reading_sessions` con `comprehension_score` no nulo. `audio_score` es `best_audio_score`.
- `streak`: días consecutivos con registro en `activity_days`, hasta hoy o ayer. `best_days` es la racha más larga.
- `inflection_points`: vienen de las estrategias registradas (`strategies`) y de cambios de formato en `lesson_events`. Se emite un punto cuando el promedio del tema sube o baja 10 puntos o más en los 14 días posteriores a `applied_at`. `avg_before` es el puntaje ese día, `avg_after` el de 14 días después y `delta = avg_after - avg_before`, en puntos porcentuales.
- Fechas: `trend[].date`, `mental_math_sessions[].date`, `reading_sessions[].date` y `cycle_start` son `YYYY-MM-DD`. `inflection_points[].applied_at` llega como datetime ISO (modelo compartido con §2.8) y el cliente usa sus 10 primeros caracteres.
- `reference_level`: se calcula con el dominio general (promedio de `score`): menos de 30 → nivel 1, de 30 a 44 → 2, de 45 a 59 → 3, de 60 a 79 → 4, de 80 a 89 → 5, 90 o más → 6. `label` y `description` salen de una tabla fija en el backend. Es una referencia inspirada en los niveles de PISA, no una evaluación oficial, y la interfaz lo dice.
- `recommendations`: se generan para el tema con menor `score` y para el de mayor `score`. Gemini solo redacta la acción sugerida a partir del tema, sus prerrequisitos y los gustos del alumno. No añade contenido del curso (Regla de Oro).


### 2.11 `GET /api/math/leaderboard` (rol: `student` miembro del aula, o `teacher` dueño)

Ranking grupal del aula. El cliente lo consulta al abrir la pantalla y lo repite cada 5 segundos (sondeo) mientras esté visible, y de inmediato al terminar una partida. No hay suscripciones en tiempo real a la base de datos.
Query: `classroom_id` (uuid).

```ts
export interface LeaderboardEntry {
  student_id: string;
  name: string; // nombre abreviado, por ejemplo "Valeria M."
  points: number; // suma de `math_game_scores.points` + `classroom_members.bonus_points`
  is_me: boolean;
}
export interface LeaderboardResponse {
  classroom_id: string;
  generated_at: string;
  entries: LeaderboardEntry[]; // ordenadas por `points` descendente
}
```

```python
class LeaderboardEntry(BaseModel):
    student_id: UUID
    name: str
    points: int
    is_me: bool

class LeaderboardResponse(BaseModel):
    classroom_id: UUID
    generated_at: datetime
    entries: list[LeaderboardEntry]
```

- El nombre se abrevia (nombre y inicial del apellido) porque los alumnos son menores de edad.
- Para el `teacher` dueño del aula, `is_me` es siempre `false`.
- Cada respuesta trae el ranking completo y ordenado: el cliente reemplaza la lista y no calcula nada. Los puntos extra del docente (§2.16) aparecen en la siguiente consulta.
- Incluye a todos los alumnos del aula (con 0 puntos si no han jugado). Orden: puntos descendente y, en empate, nombre. Un usuario que no es miembro ni dueño del aula recibe `FORBIDDEN`.

### 2.12 `GET /api/social/streak-friends` (rol: `student`)

Racha diaria, código de invitación y comparación semanal con los compañeros del aula (requisito D4 CA4).
Query: `classroom_id` (uuid).

```ts
export interface StreakWeekDay {
  date: string; // YYYY-MM-DD
  active: boolean; // hay registro en `activity_days`
}
export interface StreakInfo {
  current_days: number;
  best_days: number;
  week: StreakWeekDay[]; // 7 días, de lunes a domingo de la semana actual
}
export interface FriendWeekly {
  student_id: string;
  name: string; // abreviado
  weekly_points: number;
  is_me: boolean;
}
export interface StreakFriendsResponse {
  classroom_id: string;
  generated_at: string;
  streak: StreakInfo;
  invite_code: string; // `classrooms.invite_code`
  friends: FriendWeekly[]; // ordenados por `weekly_points` descendente, máximo 20
}
```

```python
class StreakWeekDay(BaseModel):
    date: dt.date
    active: bool

class StreakInfo(BaseModel):
    current_days: int
    best_days: int
    week: list[StreakWeekDay] = Field(min_length=7, max_length=7)

class FriendWeekly(BaseModel):
    student_id: UUID
    name: str
    weekly_points: int
    is_me: bool

class StreakFriendsResponse(BaseModel):
    classroom_id: UUID
    generated_at: datetime
    streak: StreakInfo
    invite_code: str
    friends: list[FriendWeekly]
```

- "Amigos" son los compañeros del mismo aula. No hay tabla de amistades.
- `invite_code` es el código de 6 caracteres del aula (`classrooms.invite_code`), para invitar a otros compañeros.
- `weekly_points` suma `math_game_scores.points` de la semana actual (lunes a domingo) y no incluye `bonus_points`.
- La racha usa `activity_days`, igual que `GET /api/progress/me` (§2.10).

### 2.13 `GET /api/learning/home` (rol: `student`)

Tarjetas de la vista **Aprender** y la recomendación de enfoque diario, de todas las aulas del alumno.

```ts
export type StudyCategory = "lessons" | "reading" | "remedial";
export type StudyBadge = "visual" | "text" | "audio" | "live_voice" | "practice";
export interface StudyCard {
  id: string;
  category: StudyCategory;
  classroom_id: string;
  topic_id: string;
  topic_title: string;
  subject: string; // `classrooms.subject`
  subject_area: SubjectArea; // §2.10
  title: string;
  description: string;
  badge: StudyBadge;
  progress: number; // 0-100
  minutes: number; // duración estimada
  remedial_set_id: string | null; // solo si category = "remedial"
}
export interface DailyFocus {
  card_id: string; // id de una tarjeta de `cards`
  headline: string;
  reason: string;
  based_on: string[]; // fuentes: diagnóstico, gustos, temario
}
export interface LearningHomeResponse {
  generated_at: string;
  daily_focus: DailyFocus | null;
  cards: StudyCard[];
}
```

```python
StudyCategory = Literal["lessons", "reading", "remedial"]
StudyBadge = Literal["visual", "text", "audio", "live_voice", "practice"]

class StudyCard(BaseModel):
    id: str
    category: StudyCategory
    classroom_id: UUID
    topic_id: UUID
    topic_title: str
    subject: str
    subject_area: SubjectArea
    title: str
    description: str
    badge: StudyBadge
    progress: float = Field(ge=0, le=100)
    minutes: int = Field(ge=1)
    remedial_set_id: UUID | None = None

class DailyFocus(BaseModel):
    card_id: str
    headline: str
    reason: str
    based_on: list[str]

class LearningHomeResponse(BaseModel):
    generated_at: datetime
    daily_focus: DailyFocus | None = None
    cards: list[StudyCard]
```

- `lessons` y `reading`: una tarjeta por tema del ciclo que tenga material. Al abrirla, el cliente llama a `POST /api/lessons/adapt` (§2.2) o `POST /api/reading/generate` (§2.3) con `classroom_id` y `topic_id`. Los temas sin material no generan tarjeta (Regla de Oro).
- `remedial`: una tarjeta por serie de `remedial_sets`. Al abrirla, el cliente llama a §2.14.
- `badge`: en `lessons` sale de `profiles.interests.preferred_modality` (`visual`→`visual`, `reading`→`text`, `auditory`→`audio`). `reading` usa `live_voice` y `remedial` usa `practice`.
- `progress`: en `lessons` y `reading` es el último `score` del tema en `topic_score_events`, o 0. En `remedial` es `remedial_sets.best_first_try_pct`.
- `daily_focus`: se elige el tema previo con mayor rezago. Gemini solo redacta `headline` y `reason` con los datos del diagnóstico, los temas previos y los gustos del alumno, sin añadir contenido del curso. Es `null` si no hay datos suficientes.

### 2.14 `GET /api/learning/remedial/{set_id}` y `POST /api/learning/remedial/{set_id}/result` (rol: `student`)

Práctica de nivelación guiada, sin reloj, sobre temas previos con rezago.

```ts
export type RemedialSkill = "addition" | "fractions"; // ampliable
export interface RemedialExercise {
  id: string;
  skill: RemedialSkill;
  prompt: string; // "27 + 15"
  accepted_answers: string[]; // en minúsculas y sin espacios; el decimal usa punto
  display_answer: string;
  hint_title: string;
  everyday_hint: string; // ejemplo de la vida diaria que se muestra al fallar
  worked_example: string; // procedimiento paso a paso
}
export interface RemedialSet {
  id: string;
  title: string;
  prerequisite: { classroom_id: string; topic_id: string; title: string }; // tema previo que se refuerza
  exercises: RemedialExercise[];
}
export interface SubmitRemedialResultRequest {
  first_try_correct: number; // ejercicios resueltos sin pista
  total: number;
}
export interface SubmitRemedialResultResponse {
  set_id: string;
  progress: number; // 0-100, igual a `best_first_try_pct`
  best_first_try_pct: number;
}
```

```python
RemedialSkill = Literal["addition", "fractions"]

class RemedialExercise(BaseModel):
    id: str
    skill: RemedialSkill
    prompt: str
    accepted_answers: list[str] = Field(min_length=1)
    display_answer: str
    hint_title: str
    everyday_hint: str
    worked_example: str

class RemedialPrerequisite(BaseModel):
    classroom_id: UUID
    topic_id: UUID
    title: str

class RemedialSet(BaseModel):
    id: UUID
    title: str
    prerequisite: RemedialPrerequisite
    exercises: list[RemedialExercise] = Field(min_length=1)

class SubmitRemedialResultRequest(BaseModel):
    first_try_correct: int = Field(ge=0)
    total: int = Field(ge=1)

class SubmitRemedialResultResponse(BaseModel):
    set_id: UUID
    progress: float = Field(ge=0, le=100)
    best_first_try_pct: float = Field(ge=0, le=100)
```

- Las operaciones y respuestas se generan por reglas a partir del tema previo (`kind = prerequisite`). Gemini solo redacta `hint_title`, `everyday_hint` y `worked_example`, con los gustos del alumno y sin añadir contenido del curso.
- `accepted_answers` viaja al cliente y la corrección es local. Si se quiere ocultar, se mueve a un endpoint de verificación en Fase 2 (igual que en §2.3).
- Errores: `NOT_FOUND`, `FORBIDDEN` si la serie no es del alumno, y `NO_TEACHER_MATERIAL` (422) si el tema previo no tiene material.
- El `POST` actualiza `best_first_try_pct` (conserva el mayor) e incrementa `attempts`.
### 2.15 `GET /api/teacher/overview` (rol: `teacher`)

Resumen de todas las aulas del docente para el Panel Docente. El detalle de cada aula está en §2.8.

```ts
export interface TeacherClassroomSummary {
  id: string;
  name: string;
  subject: string;
  subject_area: SubjectArea; // §2.10
  grade_group: string;
  invite_code: string; // 6 caracteres
  student_count: number;
  overall_avg: number | null; // null si aún no hay datos
  at_risk_count: number;
  topics_pending_review: number; // temas con `status = review`
}
export interface TeacherOverviewResponse {
  teacher_id: string;
  generated_at: string;
  classrooms: TeacherClassroomSummary[];
}
```

```python
class TeacherClassroomSummary(BaseModel):
    id: UUID
    name: str
    subject: str
    subject_area: SubjectArea
    grade_group: str
    invite_code: str = Field(min_length=6, max_length=6)
    student_count: int = Field(ge=0)
    overall_avg: float | None = Field(default=None, ge=0, le=100)
    at_risk_count: int = Field(ge=0)
    topics_pending_review: int = Field(ge=0)

class TeacherOverviewResponse(BaseModel):
    teacher_id: UUID
    generated_at: datetime
    classrooms: list[TeacherClassroomSummary]
```

### 2.16 `POST /api/classrooms/{id}/bonus-points` (rol: `teacher` dueño del aula)

Otorga puntos extra a un alumno en el ranking del juego rápido (requisito A5).

```ts
export interface GrantBonusPointsRequest {
  student_id: string;
  points: number; // entero entre 1 y 50
  reason: string; // máximo 140 caracteres
}
export interface GrantBonusPointsResponse {
  student_id: string;
  bonus_points: number; // total vigente de `classroom_members.bonus_points`
  total_points: number; // juego rápido + puntos extra, el valor del ranking
}
```

```python
class GrantBonusPointsRequest(BaseModel):
    student_id: UUID
    points: int = Field(ge=1, le=50)
    reason: str = Field(min_length=1, max_length=140)

class GrantBonusPointsResponse(BaseModel):
    student_id: UUID
    bonus_points: int
    total_points: int
```

Inserta en `bonus_point_events` y suma a `classroom_members.bonus_points`. Todos los clientes del aula ven el cambio en su siguiente consulta de §2.11. Errores: `FORBIDDEN` si el aula no es del docente, `NOT_FOUND` si el alumno no es miembro y `VALIDATION_ERROR` (puntos fuera de 1 a 50, o motivo vacío o de más de 140 caracteres). El alta del evento y la suma de `bonus_points` ocurren en una sola transacción.

### 2.17 Motor adaptativo PISA (rol: `student`)

Mide cada partida de Retos, actualiza la habilidad θ por dominio y devuelve la dificultad y las banderas de interfaz. El `student_id` sale del token de sesión de Foundathyon: nunca viaja en el cuerpo. El ajedrez no se mide (dos personas en el mismo dispositivo) y devuelve `VALIDATION_ERROR`. Los errores usan `detail: { code, message }` de `ApiError`.

```ts
export type GameId = "batalla" | "calculo" | "sudoku" | "ajedrez" | "quince" | "buscaminas" | "tangram" | "tetris" | "memorama";
export type DomainId = "MATH" | "READ" | "SCIE" | "COMP";
export type DifficultyLevel = "facil" | "medio" | "dificil";

export interface UxAdaptationFlags {
  hide_timers: boolean;             // ansiedad >= 0.75
  auto_enable_scaffolding: boolean; // autoeficacia <= -0.60
}
export interface DomainAbility {
  domain_id: DomainId;
  theta: number;                    // -3.5..3.5
  pisa_scaled_score: number;        // 500 + theta * 100
  pisa_level: number;               // 1..6
  pisa_label: string;               // "Nivel 3", "Nivel 1b/1c", ...
  items_completed: number;
}
```

**`POST /api/adaptive/game-attempts`**

```ts
export interface GameAttemptRequest {
  game_id: GameId;
  level: DifficultyLevel | null;    // nivel jugado; null si el juego no tiene niveles
  completed: boolean;
  general: {
    first_action_latency_ms: number | null;
    total_duration_ms: number;      // 0..86 400 000
    idle_time_ms: number;
    tab_blur_count: number;
    hints_requested_count: number;
    restart_click_count: number;
  };
  metrics: Record<string, number>;  // propias del juego, ver tabla
  events: { event_type: "WINDOW_BLUR" | "WINDOW_FOCUS"; elapsed_ms: number }[]; // máx. 200
}
export interface GameAttemptResponse {
  attempt_id: string;
  is_rapid_guess: boolean;
  score_ratio: number;              // 0..1
  beta: number;
  theta_before: number;
  ability: DomainAbility;           // ya con el θ nuevo
  ux_adaptation: UxAdaptationFlags;
}
```

Métricas obligatorias por juego (`metrics`). Cualquier otra clave numérica se guarda sin validar.

| `game_id`    | Obligatorias                                   | `score_ratio`                                                  |
| ------------ | ---------------------------------------------- | -------------------------------------------------------------- |
| `sudoku`     | `error_count`                                  | Completado: 1 − min(0.5, 0.1 · errores). Si no, 0              |
| `memorama`   | `attempts`, `pairs`                            | Completado: pares / intentos. Si no, 0                         |
| `buscaminas` | —                                              | 1 si ganó, 0 si perdió                                         |
| `quince`     | `moves`                                        | 1 si lo resolvió                                               |
| `tangram`    | —                                              | 1 si completó la figura                                        |
| `tetris`     | `lines`                                        | min(1, líneas / 20)                                            |
| `calculo`    | `correct`, `total`, `avg_response_ms`, `max_level` | aciertos / total                                           |
| `batalla`    | `correct`, `total`, `avg_response_ms`          | aciertos / total                                               |

Errores: `VALIDATION_ERROR` (422) si faltan métricas, son negativas o el juego no se mide; `UNAUTHORIZED` (401); `FORBIDDEN` (403) si el rol no es `student`.

**`GET /api/adaptive/difficulty/{game_id}`**

```ts
export interface DifficultyRecommendation {
  game_id: GameId;
  domain_id: DomainId;
  theta: number;
  target_beta: number;              // theta + 0.25 (Zona de Desarrollo Próximo)
  recommended_level: DifficultyLevel | null; // solo sudoku, memorama y buscaminas
  ux_adaptation: UxAdaptationFlags;
}
```

**`GET /api/adaptive/profile`**

```ts
export interface AdaptiveProfileResponse {
  student_id: string;
  abilities: DomainAbility[];       // siempre los 4 dominios; sin datos, theta 0
  indices: { anxiety: number; self_efficacy: number; perseverance: number; metacognition: number };
  ux_adaptation: UxAdaptationFlags;
  reference_level: ReferenceLevel | null; // §2.10; null sin intentos válidos
}
```

Reglas del servidor (detalle en `docs/ADAPTIVE_ENGINE.md`): adivinación rápida congela θ, `reference_level` es el nivel PISA del θ medio de los dominios con datos y tiene la misma forma que en `GET /api/progress/me`.

### 2.18 Registro de eventos de aprendizaje

Los reportes dependen de dos tablas que escribe el backend (`backend/app/services/learning_events.py`). El cliente nunca las escribe.

| Acción del alumno | `topic_score_events` | `activity_days` | Otros |
| --- | --- | --- | --- |
| `POST /api/feyn/chat` | `feyn`: `mastery_score` del tema | sí | Crea o actualiza `feyn_sessions` (`coverage`, `struggles` con los conceptos faltantes, `mastered` si ≥ 85 y sin faltantes; una vez dominada no se desmarca) |
| `POST /api/math/quick-game/submit` | `quiz`: porcentaje de aciertos en las preguntas de cada tema (solo preguntas `class_topic` respondidas) | sí | |
| `POST /api/lessons/adapt` | no | sí | |
| `POST /api/adaptive/game-attempts` | no | sí | |

- Si falla el registro, el alumno igual recibe la respuesta de Feyn o de la lección (se escribe en el log).
- Cada evento revisa el tema: si estaba `taught` y el promedio del último puntaje de cada alumno queda bajo 60 %, pasa a `review` (requisito A4 CA3). Se decide con al menos 3 alumnos con puntaje (o todos si el aula tiene menos). Nunca regresa solo a `taught`.
- Fuentes `diagnostic`, `reading` y `lesson`: se registrarán con sus endpoints (diagnóstico y lectura).

---

---

## 3. Endpoints de datos (acceso a PostgreSQL solo mediante el backend)

El frontend no usa `supabase-js` ni se conecta a ninguna base de datos. Estas son las operaciones de datos básicas. Todas exigen el token de sesión de Foundathyon (§0). El backend resuelve el usuario y su rol desde `public.profiles`, verifica la pertenencia al aula y ejecuta la consulta con `DATABASE_URL`.

| Operación | Endpoint | Rol | Qué hace el backend |
| --- | --- | --- | --- |
| Iniciar sesión | Foundathyon Auth (`api.foundathyon.com`) | Cualquiera | Google OAuth2 o correo y contraseña. El navegador obtiene el token de sesión y lo envía al backend. |
| Perfil propio | `GET /api/me` | Cualquiera | Valida el token. Si es el primer acceso, ejecuta `INSERT INTO public.profiles (id, role, full_name) ... ON CONFLICT (id) DO NOTHING` y devuelve `{ id, role, full_name, interests, onboarding_completed }`. |
| Editar perfil e intereses | `PATCH /api/me` | Cualquiera | Solo `full_name`, `interests` y `onboarding_completed`. Ignora cualquier otro campo, incluido `role`. |
| Listar mis aulas | `GET /api/classrooms` | `teacher`, `student` | Docente: las que creó (`teacher_id`). Alumno: aquellas donde es miembro (`classroom_members.student_id`). Devuelve los campos de `classrooms` más `teacher_name`. |
| Crear aula | `POST /api/classrooms` | `teacher` | Cuerpo `{ name, subject, subject_area, grade_group }`. El trigger SQL genera `invite_code` y el backend devuelve el aula con su código. |
| Editar o borrar aula | `PATCH` / `DELETE /api/classrooms/{id}` | `teacher` dueño | Solo `name`, `subject`, `subject_area`, `grade_group`. Nunca `invite_code` ni `teacher_id`. |
| Regenerar código | `POST /api/classrooms/{id}/invite-code` | `teacher` dueño | Llama `public.regenerate_invite_code(p_classroom_id, p_teacher_id)` y devuelve `{ invite_code }`. `42501` → `403 FORBIDDEN`. |
| Unirse con código | `POST /api/classrooms/join` | `student` | Cuerpo `{ code }`. Llama `public.join_classroom(p_code, p_student_id)` y devuelve `{ classroom_id }`. `42501` → `403 FORBIDDEN`, `P0002` → `404 NOT_FOUND`. |
| Alumnos del aula | `GET /api/classrooms/{id}/members` | `teacher` dueño | Lista `{ student_id, full_name, joined_at, bonus_points }` (requisito A1 CA4). |
| Temas y calendario | `GET /api/classrooms/{id}/topics` | `teacher` dueño, `student` miembro | Devuelve las columnas de `syllabus_topics` sin `material_text`. A los alumnos nunca se les envía ese texto. |
| Crear, editar y borrar temas | `POST` / `PATCH` / `DELETE /api/classrooms/{id}/topics[/{topic_id}]` | `teacher` dueño | Escribe `title`, `kind`, `scheduled_date`, `status` y `position`. `material_text` y `material_files` solo cambian con `POST /api/materials/upload` (§2.1). |
| Ranking del aula | `GET /api/math/leaderboard` | `student`, `teacher` | Ver §2.11. Se consulta cada 5 segundos mientras la pantalla esté abierta. |

Los esquemas de cuerpo y respuesta están en `backend/app/schemas/classrooms.py` y siguen los nombres de columnas de §1. Detalles de la implementación: solo el docente dueño recibe `invite_code` y `student_count` en `GET /api/classrooms`; `PATCH /api/me` ignora `role`; `TopicResponse` incluye `material_files` y nunca `material_text`.

El anti-trampa se envía con la entrega del diagnóstico. Endpoint pendiente de definir: `POST /api/diagnostics/prior-knowledge/submit` con `{ diagnostic_id, answers, integrity_events }`.

## 4. Pendientes del contrato

1. Endpoints de diagnóstico de conocimientos previos (generar y entregar) y de verificación del modo cloze.
2. Límite de uso (rate limit) por usuario para los endpoints con Gemini y para `POST /api/classrooms/join` (hoy un alumno puede probar códigos sin límite).
3. `GET /api/progress/me` (§2.10) debe tomar `reference_level` de `GET /api/adaptive/profile` cuando exista su router.
4. Confirmar que `FOUNDATHYON_APP_ID` es el `aud` real de los access tokens y que `GET {BASE}/api/v1/jwks/{APP_ID}` responde 200. `core/security.py` verifica el access token RS256 con ese JWKS (`typ` = `at+jwt`, `iss`, `aud`, `exp`; `sub` es el UUID del usuario).
5. Endpoints sin implementar en el backend, cuyas pantallas del frontend siguen con datos de ejemplo: §2.3 y §2.4 (lectura), §2.6 (cálculo mental), §2.10 (progreso), §2.12 (rachas y amigos), §2.13 y §2.14 (Aprender y nivelación). El reporte individual (§2.9) existe en el backend pero no tiene pantalla.
7. Separar en un archivo propio, aplicable al proyecto de Supabase, el bloque de buckets que hoy está al final de `0001_core_schema.sql` (usa `storage.buckets`, que no existe en la base de Foundathyon).
8. Si el sondeo de §2.11 resulta insuficiente, evaluar SSE o WebSocket desde FastAPI.

Resueltos: reportes del aula y estrategias (§2.8), reporte individual (§2.9, solo backend), resumen docente (§2.15) y registro de `topic_score_events` y `activity_days` (§2.18), juego rápido (§2.7), ranking (§2.11) y puntos extra (§2.16), autenticación con Foundathyon (backend y frontend), `/api/me`, aulas, temas, `POST /api/materials/upload`, `POST /api/lessons/adapt`, `POST /api/feyn/chat` con material en el servidor y motor adaptativo (§2.17) conectado al frontend. Todas las tablas de §1 tienen migración en `supabase/migrations/` (`0001_core_schema.sql` y `0002_adaptive_engine.sql`), incluida `strategies`.
