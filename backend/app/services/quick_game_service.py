"""Juego rápido: generación de preguntas, puntaje y nombres del ranking. Funciones sin red ni base de datos.

Las operaciones básicas se generan por reglas (proceso PISA `MATH_EMPLOY`, ver `pisa_catalog`). Las preguntas de
tema las redacta Gemini a partir del material del docente y el servidor solo conserva las que citan texto literal
del material (Regla de Oro). La respuesta correcta nunca sale del servidor mientras la partida está abierta.
"""
import hashlib
import math
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.schemas.games import TopicQuestion
from app.services.lesson_service import verified_quotes

QUICK_GAME_SECONDS = 45
DEFAULT_QUESTIONS = 20
# Cada cuarta pregunta es de un tema del curso, si hay material con preguntas verificables.
TOPIC_EVERY = 4

BASE_POINTS = 100
SPEED_BONUS_MAX = 50
SPEED_WINDOW_MS = 5000
# Un alumno no responde en menos de esto: evita que un cliente falso cobre el bono de velocidad completo.
MIN_RESPONSE_MS = 250
# Tiempo que el cliente muestra el resultado antes de la siguiente pregunta, más la latencia de red.
LATENCY_SLACK_MS = 1500
# Margen para contestar la última pregunta justo al terminar el reloj.
END_GRACE_SECONDS = 5

_MAX_TOPIC_CACHE = 200
_topic_cache: dict[str, list[TopicQuestion]] = {}


def _half_up(value: float) -> int:
    """Redondeo como `Math.round` de JavaScript (la mitad sube), para igualar el puntaje que ve el cliente."""
    return math.floor(value + 0.5)


def combo_multiplier(combo: int) -> float:
    """x1 → x3 (tope): sube 0.5 cada 3 aciertos seguidos."""
    return min(3.0, 1 + (combo // 3) * 0.5)


def score_for_answer(response_ms: int, combo: int) -> int:
    """`combo` incluye el acierto actual."""
    speed = max(0.0, 1 - response_ms / SPEED_WINDOW_MS)
    base = BASE_POINTS + _half_up(SPEED_BONUS_MAX * speed)
    return _half_up(base * combo_multiplier(combo))


def effective_response_ms(claimed_ms: int, gap_ms: int) -> int:
    """Tiempo de respuesta que se usa para puntuar.

    `gap_ms` es el tiempo real transcurrido en el servidor desde la respuesta anterior (o el inicio). El cliente no
    puede declarar menos que eso menos el margen de red y de la animación de resultado.
    """
    return max(claimed_ms, MIN_RESPONSE_MS, gap_ms - LATENCY_SLACK_MS)


def tally(questions: list[dict[str, Any]], answers: list[dict[str, Any]]) -> tuple[int, int, int]:
    """Puntos, aciertos y total respondido, en el orden en que se contestó."""
    correct_by_id = {q["id"]: q["correct_index"] for q in questions}
    points = correct = combo = 0
    for answer in answers:
        if correct_by_id.get(answer["question_id"]) == answer["choice_index"]:
            correct += 1
            combo += 1
            points += score_for_answer(int(answer["response_ms"]), combo)
        else:
            combo = 0
    return points, correct, len(answers)


def topic_scores(questions: list[dict[str, Any]], answers: list[dict[str, Any]]) -> list[tuple[str, float]]:
    """Porcentaje de aciertos por tema, solo con las preguntas de tema que el alumno respondió."""
    topic_by_question = {q["id"]: q["topic_id"] for q in questions if q.get("topic_id")}
    correct_by_question = {q["id"]: q["correct_index"] for q in questions}
    seen: dict[str, list[bool]] = {}
    for answer in answers:
        topic_id = topic_by_question.get(answer["question_id"])
        if topic_id is not None:
            seen.setdefault(topic_id, []).append(correct_by_question[answer["question_id"]] == answer["choice_index"])
    return [(topic, 100.0 * sum(hits) / len(hits)) for topic, hits in seen.items()]


def abbreviate_name(full_name: str) -> str:
    """Nombre y inicial del primer apellido ("Valeria M."): los alumnos son menores de edad."""
    parts = full_name.split()
    if not parts:
        return "Alumno"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[1][0].upper()}."


# --- Preguntas -----------------------------------------------------------------------------------


def _place(
    rng: random.Random, prompt: str, correct: str, wrong: str, source: str, topic_id: str | None = None
) -> dict[str, Any]:
    correct_index = rng.randint(0, 1)
    options = [correct, wrong] if correct_index == 0 else [wrong, correct]
    question: dict[str, Any] = {
        "id": uuid.UUID(int=rng.getrandbits(128), version=4).hex[:12],
        "prompt": prompt,
        "options": options,
        "correct_index": correct_index,
        "source": source,
    }
    if topic_id is not None:
        question["topic_id"] = topic_id  # tema del que sale la pregunta: alimenta el puntaje del tema en los reportes
    return question


def basic_question(rng: random.Random) -> dict[str, Any]:
    kind = rng.randint(0, 2)
    if kind == 0:
        a, b = rng.randint(6, 59), rng.randint(6, 39)
        prompt, answer = f"{a} + {b}", a + b
    elif kind == 1:
        a, b = rng.randint(30, 99), rng.randint(6, 29)
        prompt, answer = f"{a} − {b}", a - b
    else:
        a, b = rng.randint(3, 12), rng.randint(3, 12)
        prompt, answer = f"{a} × {b}", a * b
    delta = rng.choice([-10, -2, -1, 1, 2, 10])
    wrong = answer + delta if answer + delta >= 0 else answer + abs(delta)
    return _place(rng, f"{prompt} = ?", str(answer), str(wrong), "basic_operation")


@dataclass(frozen=True)
class TopicSource:
    topic_id: str
    title: str
    material: str


def _cache_key(source: TopicSource) -> str:
    return f"{source.topic_id}:{hashlib.sha1(source.material.encode()).hexdigest()[:12]}"


def valid_topic_questions(candidates: list[TopicQuestion], material: str) -> list[TopicQuestion]:
    """Solo preguntas con dos opciones distintas y una cita que aparece literalmente en el material."""
    result: list[TopicQuestion] = []
    for q in candidates:
        prompt, correct, wrong = q.prompt.strip(), q.correct.strip(), q.wrong.strip()
        if not prompt or not correct or not wrong or correct.casefold() == wrong.casefold():
            continue
        if max(len(correct), len(wrong)) > 60 or not verified_quotes([q.quote], material):
            continue
        result.append(TopicQuestion(prompt=prompt, correct=correct, wrong=wrong, quote=q.quote))
    return result


def topic_questions(
    source: TopicSource,
    count: int,
    generate: Callable[[str, str, int], list[TopicQuestion]],
) -> list[TopicQuestion]:
    """Preguntas verificadas de un tema. Se guardan en memoria: la primera partida paga la llamada a Gemini."""
    key = _cache_key(source)
    cached = _topic_cache.get(key)
    if cached is None:
        cached = valid_topic_questions(generate(source.title, source.material, count), source.material)
        if len(_topic_cache) >= _MAX_TOPIC_CACHE:
            _topic_cache.pop(next(iter(_topic_cache)))
        _topic_cache[key] = cached
    return cached


def build_questions(
    count: int,
    sources: list[TopicSource],
    generate: Callable[[str, str, int], list[TopicQuestion]] | None,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Preguntas con su respuesta correcta (uso interno: antes de enviarlas se quita `correct_index`)."""
    rng = rng or random.Random()
    wanted = count // TOPIC_EVERY
    topic_part: list[dict[str, Any]] = []
    if wanted and sources and generate is not None:
        source = rng.choice(sources)
        try:
            pool = list(topic_questions(source, wanted + 3, generate))
        except Exception:  # Gemini caído o respuesta inválida: la partida sigue con operaciones básicas
            pool = []
        rng.shuffle(pool)
        topic_part = [
            _place(rng, q.prompt, q.correct, q.wrong, "class_topic", source.topic_id) for q in pool[:wanted]
        ]
    basics = [basic_question(rng) for _ in range(count - len(topic_part))]
    questions = basics + topic_part
    rng.shuffle(questions)
    return questions


def public_question(question: dict[str, Any]) -> dict[str, Any]:
    """La pregunta sin su respuesta, tal como la ve el alumno."""
    return {k: question[k] for k in ("id", "prompt", "options", "source")}
