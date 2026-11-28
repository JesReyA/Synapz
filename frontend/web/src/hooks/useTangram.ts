import { useCallback, useMemo, useRef, useState } from "react";
import {
  BOARD_AREA,
  FIGURES,
  initialLayout,
  isFigureComplete,
  matchPieces,
  polygonOf,
  snap,
} from "../lib/games/tangram.ts";
import { analyzeTangramAction, boardOverflow } from "../lib/games/tangramSignals.ts";
import type { TanPlacement, TangramFigure, TangramVia } from "../types/tangram.ts";
import { useGameTimer } from "./useGameTimer.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

const NUDGE_STEP = 0.25;
const ROTATION_STEP = 45;

/** Desplaza la pieza lo mínimo necesario para que su polígono quede dentro del tablero. */
function clampToBoard(placement: TanPlacement): TanPlacement {
  const points = polygonOf(placement);
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const p of points) {
    if (p.x < minX) minX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.x > maxX) maxX = p.x;
    if (p.y > maxY) maxY = p.y;
  }
  const right = BOARD_AREA.x + BOARD_AREA.width;
  const bottom = BOARD_AREA.y + BOARD_AREA.height;
  let dx = 0;
  let dy = 0;
  if (minX < BOARD_AREA.x) dx = BOARD_AREA.x - minX;
  else if (maxX > right) dx = right - maxX;
  if (minY < BOARD_AREA.y) dy = BOARD_AREA.y - minY;
  else if (maxY > bottom) dy = bottom - maxY;
  return dx === 0 && dy === 0 ? placement : { ...placement, x: placement.x + dx, y: placement.y + dy };
}

function firstFigure(): TangramFigure {
  const figure = FIGURES[0];
  if (!figure) throw new Error("No hay figuras del Tangram definidas");
  return figure;
}

/** Datos que el análisis necesita de una acción, calculados a partir de la pieza antes de ella. */
interface ActionContext {
  via: TangramVia;
  beforePiece: TanPlacement;
  /** Desborde bruto máximo, medido antes de ajustar la pieza al tablero. */
  overflow: number;
}

/** Gesto de arrastre en curso: solo el registro mínimo, sin análisis geométrico por movimiento. */
interface DragRecord {
  id: string;
  start: TanPlacement;
  overflow: number;
}

/** Candidatos de cada acción de teclado, antes de ajustarlos al tablero con `clampToBoard`. */
function nudged(p: TanPlacement, dx: number, dy: number): TanPlacement {
  return snap({ ...p, x: p.x + dx * NUDGE_STEP, y: p.y + dy * NUDGE_STEP });
}

function rotated(p: TanPlacement, dir: 1 | -1): TanPlacement {
  return { ...p, rotation: (((p.rotation + dir * ROTATION_STEP) % 360) + 360) % 360 };
}

/** Solo el paralelogramo cambia al voltearse. */
function flipped(p: TanPlacement): TanPlacement {
  return p.kind === "parallelogram" ? { ...p, flipped: !p.flipped } : p;
}

/** Estado del Tangram: figura elegida, posición de las 7 piezas, selección y cronómetro. */
export function useTangram() {
  const [figureId, setFigureId] = useState<string>(() => firstFigure().id);
  const signalsApi = useMoveSignals("tangram");
  const { emit, startSession } = signalsApi;
  // Las piezas iniciales se guardan una sola vez (StrictMode puede invocar dos veces el
  // inicializador) para que `latest` parta del mismo valor que el estado.
  const [initial] = useState<TanPlacement[]>(initialLayout);
  const [pieces, setPieces] = useState<TanPlacement[]>(initial);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [started, setStarted] = useState(false);

  const figure = useMemo<TangramFigure>(
    () => FIGURES.find((f) => f.id === figureId) ?? firstFigure(),
    [figureId],
  );
  const matched = useMemo(() => matchPieces(pieces, figure), [pieces, figure]);
  const complete = useMemo(() => isFigureComplete(pieces, figure), [pieces, figure]);
  const selected = useMemo(() => pieces.find((p) => p.id === selectedId) ?? null, [pieces, selectedId]);
  const { elapsed, reset: resetTimer } = useGameTimer(started && !complete);
  useReportOutcome(complete, () => ({ level: null, completed: true, metrics: { elapsed_s: elapsed } }));

  // Últimas piezas calculadas y gesto de arrastre en curso. Solo se leen y escriben dentro de
  // callbacks, nunca durante el render.
  const latest = useRef<TanPlacement[] | null>(null);
  const drag = useRef<DragRecord | null>(null);

  /**
   * Aplica el cambio a la pieza `id`. Solo si `context` está presente se analiza la acción y se
   * emiten las señales (se ignora cualquier rechazo: la partida sigue igual). El análisis y la
   * emisión van aquí, fuera de los actualizadores de setState: React puede ejecutar un
   * actualizador dos veces en StrictMode y las señales se duplicarían.
   */
  const apply = useCallback(
    (
      id: string,
      change: (piece: TanPlacement) => TanPlacement,
      context?: (piece: TanPlacement) => ActionContext,
    ) => {
      const prev = latest.current ?? initial;
      const nextPieces = prev.map((p) => (p.id === id ? change(p) : p));
      latest.current = nextPieces;
      setPieces(nextPieces);
      setStarted(true);
      const before = context ? prev.find((p) => p.id === id) : undefined;
      if (!context || !before) return;
      const { via, beforePiece, overflow } = context(before);
      const inputs = analyzeTangramAction({ figure, beforePiece, after: nextPieces, via, overflow });
      for (const input of inputs) emit(input);
    },
    [initial, figure, emit],
  );

  const select = useCallback(
    (id: string) => {
      if (complete) return;
      setSelectedId(id);
    },
    [complete],
  );

  /**
   * Mueve la pieza al centro dado sin ajustar a la rejilla (durante el arrastre). No analiza ni
   * emite: solo anota la pieza, su posición inicial y el mayor desborde bruto del gesto.
   */
  const movePiece = useCallback(
    (id: string, x: number, y: number) => {
      if (complete) return;
      const p = (latest.current ?? initial).find((q) => q.id === id);
      if (p) {
        const overflow = boardOverflow({ ...p, x, y });
        const gesture = drag.current;
        drag.current =
          gesture && gesture.id === id
            ? { ...gesture, overflow: Math.max(gesture.overflow, overflow) }
            : { id, start: p, overflow };
      }
      apply(id, (q) => clampToBoard({ ...q, x, y }));
    },
    [complete, initial, apply],
  );

  /** Al soltar: ajusta a la rejilla y mantiene la pieza dentro del tablero. Aquí se analiza el gesto. */
  const dropPiece = useCallback(
    (id: string) => {
      const gesture = drag.current?.id === id ? drag.current : null;
      drag.current = null;
      if (complete) {
        // Si el arrastre dejó la figura completa antes de soltar, `movePiece` ya aceptó esa
        // posición pero la señal del gesto (incluida `piece_fixed` con `complete: true`) aún no
        // salió. Se analiza aquí sin tocar el estado del juego, que sigue ignorando la suelta.
        // Sin gesto de esta pieza no hay nada que emitir; el gesto ya se limpió arriba.
        if (!gesture) return;
        const inputs = analyzeTangramAction({
          figure,
          beforePiece: gesture.start,
          after: latest.current ?? initial,
          via: "drag",
          overflow: gesture.overflow,
        });
        for (const input of inputs) emit(input);
        return;
      }
      apply(
        id,
        (p) => clampToBoard(snap(p)),
        (p) => ({
          via: "drag",
          beforePiece: gesture?.start ?? p,
          overflow: Math.max(gesture?.overflow ?? 0, boardOverflow(snap(p))),
        }),
      );
    },
    [complete, figure, initial, emit, apply],
  );

  /** Mueve la pieza seleccionada `dx`, `dy` pasos de rejilla (de 0.25 unidades). */
  const nudge = useCallback(
    (dx: number, dy: number) => {
      if (complete || selectedId === null) return;
      apply(
        selectedId,
        (p) => clampToBoard(nudged(p, dx, dy)),
        (p) => ({ via: "nudge", beforePiece: p, overflow: boardOverflow(nudged(p, dx, dy)) }),
      );
    },
    [complete, selectedId, apply],
  );

  const rotate = useCallback(
    (dir: 1 | -1) => {
      if (complete || selectedId === null) return;
      apply(
        selectedId,
        (p) => clampToBoard(rotated(p, dir)),
        (p) => ({ via: "rotate", beforePiece: p, overflow: boardOverflow(rotated(p, dir)) }),
      );
    },
    [complete, selectedId, apply],
  );

  /** Voltea la pieza seleccionada; solo tiene efecto en el paralelogramo. */
  const flip = useCallback(() => {
    if (complete || selectedId === null) return;
    apply(
      selectedId,
      (p) => (p.kind === "parallelogram" ? clampToBoard(flipped(p)) : p),
      // Una pieza que no es el paralelogramo no cambia: sin desborde y sin señales.
      (p) => ({
        via: "flip",
        beforePiece: p,
        overflow: p.kind === "parallelogram" ? boardOverflow(flipped(p)) : 0,
      }),
    );
  }, [complete, selectedId, apply]);

  const resetBoard = useCallback(() => {
    const layout = initialLayout();
    latest.current = layout;
    drag.current = null;
    setPieces(layout);
    setSelectedId(null);
    setStarted(false);
    resetTimer();
    startSession();
  }, [resetTimer, startSession]);

  const chooseFigure = useCallback(
    (id: string) => {
      if (!FIGURES.some((f) => f.id === id)) return;
      setFigureId(id);
      resetBoard();
    },
    [resetBoard],
  );

  return {
    figureId,
    figure,
    pieces,
    selectedId,
    selected,
    matched,
    complete,
    started,
    elapsed,
    signals: signalsApi.signals,
    select,
    movePiece,
    dropPiece,
    nudge,
    rotate,
    flip,
    chooseFigure,
    reset: resetBoard,
  };
}
