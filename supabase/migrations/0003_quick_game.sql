-- ============================================================================
-- Synapz: Juego rápido (API_CONTRACT.md §2.7). Estado de cada partida en el servidor.
-- ============================================================================
-- `GET /api/math/quick-game` crea la partida con sus preguntas y la respuesta correcta de cada una.
-- El cliente nunca recibe la respuesta: cada `POST .../answer` guarda lo que contestó y el servidor
-- calcula los puntos al cerrar la partida con `POST .../submit`, que escribe en `math_game_scores`
-- usando el `id` de esta tabla como `game_id`.
create table public.quick_games (
  id                uuid        primary key default gen_random_uuid(),
  classroom_id      uuid        not null references public.classrooms (id) on delete cascade,
  student_id        uuid        not null references public.profiles (id) on delete cascade,
  duration_seconds  integer     not null check (duration_seconds between 10 and 600),
  -- [{ id, prompt, options: [a, b], correct_index: 0|1, source }]
  questions         jsonb       not null check (jsonb_typeof(questions) = 'array'),
  -- [{ question_id, choice_index, response_ms, at }] en el orden en que se respondió
  answers           jsonb       not null default '[]'::jsonb check (jsonb_typeof(answers) = 'array'),
  created_at        timestamptz not null default now(),
  submitted_at      timestamptz
);
create index quick_games_student_idx on public.quick_games (student_id, created_at desc);
