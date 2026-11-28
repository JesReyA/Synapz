"""Conversión de θ (logits) a la escala PISA y a su nivel de desempeño. Funciones puras.

Los umbrales siguen la tabla de `marco-de-evaluación-pisa` (steering). Es la única
tabla de niveles del proyecto: no duplicar estos valores en otro archivo.
"""
from dataclasses import dataclass

from app.schemas.progress import ReferenceLevel

MAX_LEVEL = 6


@dataclass(frozen=True)
class PisaLevel:
    level: int
    label: str
    min_score: int
    description: str


# Del más alto al más bajo. `level` 1 aparece dos veces (1a y 1b/1c).
_LEVELS: tuple[PisaLevel, ...] = (
    PisaLevel(6, "Nivel 6", 669, "Desarrolla modelos y estrategias avanzadas para situaciones complejas y comunica argumentos rigurosos."),
    PisaLevel(5, "Nivel 5", 571, "Trabaja con modelos de situaciones complejas e integra distintas representaciones."),
    PisaLevel(4, "Nivel 4", 510, "Trabaja con modelos explícitos en situaciones complejas y argumenta con razonamientos estructurados."),
    PisaLevel(3, "Nivel 3", 448, "Ejecuta procedimientos claramente descritos e interpreta representaciones de distintas fuentes."),
    PisaLevel(2, "Nivel 2 (competencia básica)", 387, "Reconoce situaciones que requieren inferencias directas y extrae información de una sola fuente."),
    PisaLevel(1, "Nivel 1a", 326, "Responde preguntas de contextos familiares donde toda la información es explícita."),
    PisaLevel(1, "Nivel 1b/1c", 0, "Resuelve solo tareas rutinarias simples con instrucciones paso a paso."),
)


def theta_to_score(theta: float) -> int:
    """Puntuación PISA = 500 + θ · 100."""
    return int(round(500 + theta * 100))


def level_for_score(score: int) -> PisaLevel:
    for level in _LEVELS:
        if score >= level.min_score:
            return level
    return _LEVELS[-1]


def theta_to_placement(theta: float) -> tuple[int, PisaLevel]:
    score = theta_to_score(theta)
    return score, level_for_score(score)


def reference_level_for(theta: float) -> ReferenceLevel:
    _, level = theta_to_placement(theta)
    return ReferenceLevel(
        framework="PISA",
        level=level.level,
        max_level=MAX_LEVEL,
        label=level.label,
        description=level.description,
    )


# --- Referencia para reportes (API_CONTRACT.md §2.8 y §2.10) --------------------------------------
# Convierte un promedio de 0 a 100 en un nivel de referencia. Es una referencia inspirada en PISA, no una
# evaluación oficial: usa los nombres y descripciones de `_LEVELS`, que sigue siendo la única tabla de niveles.
# (promedio mínimo, nivel), del más alto al más bajo.
_AVERAGE_BANDS: tuple[tuple[float, int], ...] = ((90, 6), (80, 5), (60, 4), (45, 3), (30, 2), (0, 1))
DEFAULT_TARGET_LEVEL = 4


def level_for_average(average: float) -> int:
    for minimum, level in _AVERAGE_BANDS:
        if average >= minimum:
            return level
    return 1


def min_average_for_level(level: int) -> float:
    """Promedio mínimo con el que se alcanza `level` (60 para el nivel 4)."""
    return next(float(minimum) for minimum, lvl in _AVERAGE_BANDS if lvl == level)


def reference_level_for_average(average: float) -> ReferenceLevel:
    level = level_for_average(average)
    named = next(item for item in _LEVELS if item.level == level)
    return ReferenceLevel(
        framework="PISA",
        level=level,
        max_level=MAX_LEVEL,
        label=named.label,
        description=named.description,
    )
