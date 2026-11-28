"""Reportes del docente (API_CONTRACT.md §2.8, §2.9 y §2.15). Funciones puras: reciben los datos ya leídos de la base.

No usan IA: los textos de las recomendaciones son plantillas con los datos del grupo, así que no pueden inventar
contenido del curso (Regla de Oro). Todo el cálculo sale de `topic_score_events`, `activity_days` y tablas de apoyo.
"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from app.schemas.progress import TopicRecommendation
from app.schemas.reports import (
    FeynSummary,
    InflectionPoint,
    QuickGameSummary,
    ReadingSummary,
    StudentDiagnosticsSummary,
    StudentGap,
    StudentReport,
    StudentTopicScore,
    TrendPoint,
)
from app.schemas.teacher import (
    AtRiskStudent,
    ClassroomReport,
    ClassTrendPoint,
    GroupReference,
    TopicPerformance,
)
from app.services import pisa_scale
from app.services.learning_events import REVIEW_THRESHOLD

PASS_SCORE = REVIEW_THRESHOLD  # 60 %: por debajo, el alumno tiene rezago en el tema
INACTIVE_DAYS = 7
INFLECTION_WINDOW_DAYS = 14
INFLECTION_MIN_DELTA = 10.0  # puntos porcentuales
MAX_REASONS = 3
MAX_RECOMMENDATIONS = 5


@dataclass(frozen=True)
class Member:
    student_id: UUID
    full_name: str
    joined_at: datetime


@dataclass(frozen=True)
class TopicInfo:
    topic_id: UUID
    title: str
    kind: str  # "cycle" | "prerequisite"
    status: str  # "pending" | "taught" | "review"


@dataclass(frozen=True)
class ScoreEvent:
    student_id: UUID
    topic_id: UUID
    score: float
    at: datetime


@dataclass(frozen=True)
class StrategyInfo:
    strategy_id: UUID
    description: str
    applied_at: datetime
    topic_id: UUID | None


@dataclass
class ClassroomData:
    members: list[Member]
    topics: list[TopicInfo]
    events: list[ScoreEvent]  # de alumnos que siguen en el aula, de más antiguo a más reciente
    last_activity: dict[UUID, date]
    invalidated: dict[UUID, int]  # diagnósticos invalidados por alumno
    integrity_flags: int  # diagnósticos con eventos anti-trampa
    strategies: list[StrategyInfo] = field(default_factory=list)


@dataclass
class StudentData:
    member: Member
    interests: dict[str, Any]
    topics: list[TopicInfo]
    events: list[ScoreEvent]  # solo del alumno
    diagnostics: list[dict[str, Any]]  # {type, score, invalidated}, del más reciente al más antiguo
    reading_audio_scores: list[float | None]  # `best_audio_score` de cada sesión de lectura
    feyn_sessions: list[dict[str, Any]]  # {topic_id, mastered, struggles}
    games: int
    best_points: int
    strategies: list[StrategyInfo] = field(default_factory=list)


def _r(value: float) -> float:
    return round(value, 1)


# --- Series de tiempo ------------------------------------------------------------------------------


def latest_scores(events: list[ScoreEvent]) -> dict[UUID, float]:
    """Último puntaje de cada alumno. `events` va de más antiguo a más reciente."""
    latest: dict[UUID, float] = {}
    for event in events:
        latest[event.student_id] = event.score
    return latest


def average_series(events: list[ScoreEvent]) -> list[tuple[date, float]]:
    """Promedio del grupo al cierre de cada día: usa el último puntaje de cada alumno hasta ese día."""
    points: list[tuple[date, float]] = []
    latest: dict[UUID, float] = {}
    ordered = sorted(events, key=lambda e: e.at)
    for i, event in enumerate(ordered):
        latest[event.student_id] = event.score
        day = event.at.astimezone(UTC).date()
        is_last_of_day = i + 1 == len(ordered) or ordered[i + 1].at.astimezone(UTC).date() != day
        if is_last_of_day:
            points.append((day, sum(latest.values()) / len(latest)))
    return points


def value_as_of(points: list[tuple[date, float]], day: date) -> float | None:
    """Valor de la serie en `day`: el último punto de ese día o anterior. `None` si aún no había datos."""
    found: float | None = None
    for point_day, value in points:
        if point_day > day:
            break
        found = value
    return found


def _combined(series_list: list[list[tuple[date, float]]]) -> list[tuple[date, float]]:
    """Promedio de las series de varios temas en cada fecha en que alguna cambió."""
    days = sorted({d for series in series_list for d, _ in series})
    combined: list[tuple[date, float]] = []
    for day in days:
        values = [v for v in (value_as_of(series, day) for series in series_list) if v is not None]
        if values:
            combined.append((day, sum(values) / len(values)))
    return combined


def _by_topic(events: list[ScoreEvent]) -> dict[UUID, list[ScoreEvent]]:
    grouped: dict[UUID, list[ScoreEvent]] = {}
    for event in sorted(events, key=lambda e: e.at):
        grouped.setdefault(event.topic_id, []).append(event)
    return grouped


def inflection_points(
    events: list[ScoreEvent], strategies: list[StrategyInfo], now: datetime
) -> list[InflectionPoint]:
    """Estrategias cuyo efecto ya se puede medir y cambió el promedio al menos 10 puntos en 14 días.

    `avg_before` es el promedio el día de la estrategia y `avg_after` el de 14 días después. Una estrategia de un tema
    mide ese tema; una sin tema mide el promedio de todos los temas.
    """
    by_topic = _by_topic(events)
    topic_series = {topic: average_series(items) for topic, items in by_topic.items()}
    overall = _combined(list(topic_series.values()))
    today = now.astimezone(UTC).date()
    result: list[InflectionPoint] = []
    for strategy in sorted(strategies, key=lambda s: s.applied_at):
        applied = strategy.applied_at.astimezone(UTC).date()
        later = applied + timedelta(days=INFLECTION_WINDOW_DAYS)
        if later > today:
            continue  # aún no pasan los 14 días
        series = topic_series.get(strategy.topic_id, []) if strategy.topic_id else overall
        before, after = value_as_of(series, applied), value_as_of(series, later)
        if before is None or after is None or abs(after - before) < INFLECTION_MIN_DELTA:
            continue
        result.append(
            InflectionPoint(
                strategy_id=strategy.strategy_id,
                applied_at=strategy.applied_at,
                description=strategy.description,
                avg_before=_r(before),
                avg_after=_r(after),
                delta=_r(after - before),
                topic_id=strategy.topic_id,
            )
        )
    return result


# --- Reporte del aula (§2.8) ---------------------------------------------------------------------


def topic_performances(data: ClassroomData) -> list[TopicPerformance]:
    """Un renglón por tema que ya tiene puntajes, en el orden del temario."""
    by_topic = _by_topic(data.events)
    result: list[TopicPerformance] = []
    for topic in data.topics:
        events = by_topic.get(topic.topic_id)
        if not events:
            continue
        latest = latest_scores(events)
        result.append(
            TopicPerformance(
                topic_id=topic.topic_id,
                title=topic.title,
                avg_score=_r(sum(latest.values()) / len(latest)),
                students_below_threshold=sum(1 for score in latest.values() if score < PASS_SCORE),
                trend=[ClassTrendPoint(date=d, avg_score=_r(v)) for d, v in average_series(events)],
            )
        )
    return result


def at_risk_students(data: ClassroomData, now: datetime) -> list[AtRiskStudent]:
    """Alumnos con al menos una señal de rezago: puntaje bajo, diagnóstico invalidado o sin actividad."""
    today = now.astimezone(UTC).date()
    titles = {t.topic_id: t for t in data.topics}
    by_student: dict[UUID, dict[UUID, float]] = {}
    for event in sorted(data.events, key=lambda e: e.at):
        by_student.setdefault(event.student_id, {})[event.topic_id] = event.score

    result: list[AtRiskStudent] = []
    for member in data.members:
        low = sorted(
            (score, topic_id)
            for topic_id, score in by_student.get(member.student_id, {}).items()
            if score < PASS_SCORE and topic_id in titles
        )
        reasons: list[str] = []
        for _, topic_id in low:
            topic = titles[topic_id]
            reasons.append(
                f"Rezago en {topic.title}" if topic.kind == "prerequisite" else f"Menos de {PASS_SCORE:.0f} % en {topic.title}"
            )
        reasons = reasons[: MAX_REASONS - 1]  # deja lugar a las otras señales
        if data.invalidated.get(member.student_id, 0) > 0:
            reasons.append("Diagnóstico invalidado por cambios de pestaña")
        last_seen = data.last_activity.get(member.student_id) or member.joined_at.astimezone(UTC).date()
        if (today - last_seen).days > INACTIVE_DAYS:
            reasons.append(f"Sin actividad en los últimos {INACTIVE_DAYS} días")
        if reasons:
            result.append(AtRiskStudent(student_id=member.student_id, full_name=member.full_name, reasons=reasons[:MAX_REASONS]))
    return result


def recommendations(performances: list[TopicPerformance], topics: list[TopicInfo]) -> list[TopicRecommendation]:
    """Acciones contra el rezago: repasar los temas del ciclo con bajo promedio y nivelar los previos."""
    kind = {t.topic_id: t.kind for t in topics}
    weak = sorted((p for p in performances if p.avg_score < PASS_SCORE), key=lambda p: p.avg_score)
    result: list[TopicRecommendation] = []
    for perf in weak:
        n = perf.students_below_threshold
        who = "1 alumno está" if n == 1 else f"{n} alumnos están"
        if kind.get(perf.topic_id) == "prerequisite":
            text = (
                f"Asigna nivelación de «{perf.title}» antes de la siguiente unidad: {who} por debajo de "
                f"{PASS_SCORE:.0f} % en este tema previo."
            )
        else:
            text = (
                f"Repasa «{perf.title}» con otro formato o ejemplos distintos: {who} por debajo de "
                f"{PASS_SCORE:.0f} % (promedio {perf.avg_score:g} %)."
            )
        result.append(TopicRecommendation(topic_id=perf.topic_id, text=text))
    return result[:MAX_RECOMMENDATIONS]


def overall_average(performances: list[TopicPerformance]) -> float | None:
    if not performances:
        return None
    return sum(p.avg_score for p in performances) / len(performances)


def build_classroom_report(classroom_id: UUID, data: ClassroomData, now: datetime) -> ClassroomReport:
    performances = topic_performances(data)
    average = overall_average(performances) or 0.0
    ordered = sorted(performances, key=lambda p: p.avg_score)
    return ClassroomReport(
        classroom_id=classroom_id,
        generated_at=now,
        student_count=len(data.members),
        overall_avg=_r(average),
        topics=performances,
        hardest_topics=ordered[:3],
        easiest_topics=list(reversed(ordered))[:3],
        at_risk_students=at_risk_students(data, now),
        recommendations=recommendations(performances, data.topics),
        inflection_points=inflection_points(data.events, data.strategies, now),
        integrity_flags=data.integrity_flags,
        reference=GroupReference(
            framework="PISA",
            group_level=pisa_scale.reference_level_for_average(average),
            target_level=pisa_scale.DEFAULT_TARGET_LEVEL,
            target_min_score=pisa_scale.min_average_for_level(pisa_scale.DEFAULT_TARGET_LEVEL),
        ),
    )


def overview_numbers(data: ClassroomData, now: datetime) -> tuple[float | None, int, int]:
    """`(promedio o None sin datos, alumnos en riesgo, temas a repasar)` para el resumen del docente (§2.15)."""
    average = overall_average(topic_performances(data))
    pending = sum(1 for t in data.topics if t.status == "review")
    return (None if average is None else _r(average)), len(at_risk_students(data, now)), pending


# --- Reporte individual (§2.9) --------------------------------------------------------------------


def _student_series(events: list[ScoreEvent]) -> list[TrendPoint]:
    """Último puntaje de cada día."""
    by_day: dict[date, float] = {}
    for event in sorted(events, key=lambda e: e.at):
        by_day[event.at.astimezone(UTC).date()] = event.score
    return [TrendPoint(date=d, score=_r(v)) for d, v in sorted(by_day.items())]


def _latest_diagnostic(rows: list[dict[str, Any]], kind: str) -> float | None:
    for row in rows:  # del más reciente al más antiguo
        if row["type"] == kind and not row["invalidated"] and row["score"] is not None:
            return _r(float(row["score"]))
    return None


def build_student_report(
    classroom_id: UUID, data: StudentData, rank: int | None, now: datetime
) -> StudentReport:
    by_topic = _by_topic(data.events)
    info = {t.topic_id: t for t in data.topics}
    topic_scores = [
        StudentTopicScore(
            topic_id=topic.topic_id,
            title=topic.title,
            score=_r(by_topic[topic.topic_id][-1].score),
            trend=_student_series(by_topic[topic.topic_id]),
        )
        for topic in data.topics
        if topic.topic_id in by_topic
    ]
    gaps = [
        StudentGap(topic_id=t.topic_id, title=t.title)
        for t in topic_scores
        if info[t.topic_id].kind == "prerequisite" and t.score < PASS_SCORE
    ]
    audio = [s for s in data.reading_audio_scores if s is not None]
    mastered = [info[s["topic_id"]].title for s in data.feyn_sessions if s["mastered"] and s["topic_id"] in info]
    struggles = Counter(
        item.strip().casefold() for s in data.feyn_sessions for item in s["struggles"] if item.strip()
    )

    advice: list[str] = []
    for gap in gaps:
        advice.append(f"Nivelar «{gap.title}» antes de seguir con el temario.")
    for topic in sorted(topic_scores, key=lambda t: t.score):
        if topic.score < PASS_SCORE and info[topic.topic_id].kind == "cycle":
            advice.append(f"Reforzar «{topic.title}»: su último puntaje fue {topic.score:g} %.")
    if data.diagnostics and any(row["invalidated"] for row in data.diagnostics):
        advice.append("Repetir el diagnóstico sin cambiar de pestaña: un intento se invalidó.")

    return StudentReport(
        student_id=data.member.student_id,
        classroom_id=classroom_id,
        full_name=data.member.full_name,
        generated_at=now,
        interests_summary=_interests(data.interests),
        diagnostics=StudentDiagnosticsSummary(
            prior_knowledge_score=_latest_diagnostic(data.diagnostics, "prior_knowledge"),
            mental_math_score=_latest_diagnostic(data.diagnostics, "mental_math"),
            gaps=gaps,
            invalidated_attempts=sum(1 for row in data.diagnostics if row["invalidated"]),
        ),
        topics=topic_scores,
        reading=ReadingSummary(
            sessions=len(data.reading_audio_scores),
            avg_audio_score=_r(sum(audio) / len(audio)) if audio else None,
            best_audio_score=_r(max(audio)) if audio else None,
        ),
        feyn=FeynSummary(
            sessions=len(data.feyn_sessions),
            mastered_topics=mastered,
            frequent_struggles=[text for text, _ in struggles.most_common(5)],
        ),
        quick_game=QuickGameSummary(games=data.games, best_points=data.best_points, current_rank=rank),
        inflection_points=inflection_points(data.events, data.strategies, now),
        recommendations=advice[:MAX_RECOMMENDATIONS],
    )


def _interests(raw: dict[str, Any]) -> list[str]:
    items: list[str] = []
    for key in ("likes", "hobbies"):
        values = raw.get(key)
        if isinstance(values, list):
            items += [v.strip() for v in values if isinstance(v, str) and v.strip()]
    return list(dict.fromkeys(items))[:6]

