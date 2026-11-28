import { useCallback, useEffect, useRef, useState } from "react";
import { scoreForAnswer } from "../lib/quickGame.ts";
import { useReportOutcome } from "./useReportOutcome.ts";
import { ApiRequestError } from "../services/api.ts";
import { answerQuickGame, fetchQuickGame, requestLeaderboardRefresh, submitQuickGame } from "../services/gamesApi.ts";
import type { QuickGameAnswer, QuickGameResponse, SubmitQuickGameResponse } from "../types/challenges.ts";

export type QuickGamePhase = "idle" | "loading" | "playing" | "finished";

export interface AnswerFeedback {
  chosen: 0 | 1;
  /** `null` mientras el servidor confirma la respuesta. */
  correct: boolean | null;
  gained: number;
}

interface Stats {
  points: number;
  correct: number;
  combo: number;
  bestCombo: number;
  answers: QuickGameAnswer[];
}

const EMPTY_STATS: Stats = { points: 0, correct: 0, combo: 0, bestCombo: 0, answers: [] };
const FEEDBACK_MS = 550;
const TICK_MS = 100;

/**
 * Partida de duelo rápido. El servidor guarda las respuestas correctas: cada elección se confirma con
 * `POST .../answer` y el puntaje oficial llega al cerrar la partida con `POST .../submit`.
 * Los puntos que se ven mientras se juega son una estimación con la misma fórmula.
 */
export function useQuickGame(classroomId: string | null) {
  const [phase, setPhase] = useState<QuickGamePhase>("idle");
  const [game, setGame] = useState<QuickGameResponse | null>(null);
  const [index, setIndex] = useState(0);
  const [remainingMs, setRemainingMs] = useState(0);
  const [stats, setStats] = useState<Stats>(EMPTY_STATS);
  const [feedback, setFeedback] = useState<AnswerFeedback | null>(null);
  const [result, setResult] = useState<SubmitQuickGameResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const statsRef = useRef<Stats>(EMPTY_STATS);
  const startedAtRef = useRef(0);
  const questionStartRef = useRef(0);
  const finishedRef = useRef(true);
  const inflightRef = useRef<Promise<unknown> | null>(null);

  useReportOutcome(phase === "finished", () => {
    const answers = statsRef.current.answers;
    const totalMs = answers.reduce((sum, a) => sum + a.response_ms, 0);
    return {
      level: null,
      completed: true,
      metrics: {
        correct: statsRef.current.correct,
        total: answers.length,
        avg_response_ms: answers.length === 0 ? 0 : Math.round(totalMs / answers.length),
        best_combo: statsRef.current.bestCombo,
      },
    };
  });

  /** Cierra la partida una sola vez (por tiempo, por última pregunta o por un error de red) y pide el puntaje. */
  const finish = useCallback((activeGame: QuickGameResponse) => {
    if (finishedRef.current) return;
    finishedRef.current = true;
    setPhase("finished");
    // Si hay una respuesta en camino, se espera para que cuente en el puntaje.
    const pending = inflightRef.current ?? Promise.resolve();
    void pending
      .catch(() => undefined)
      .then(() => submitQuickGame(activeGame.game_id))
      .then((response) => {
        setResult(response);
        requestLeaderboardRefresh();
      })
      .catch((err: unknown) => {
        setError(err instanceof ApiRequestError ? err.message : "No se pudo guardar tu puntaje.");
      });
  }, []);

  const start = useCallback(async () => {
    if (!classroomId) {
      setError("Únete a un aula para jugar el duelo rápido.");
      return;
    }
    setPhase("loading");
    setError(null);
    try {
      const next = await fetchQuickGame(classroomId);
      statsRef.current = EMPTY_STATS;
      setStats(EMPTY_STATS);
      setGame(next);
      setIndex(0);
      setFeedback(null);
      setResult(null);
      setRemainingMs(next.duration_seconds * 1000);
      startedAtRef.current = Date.now();
      questionStartRef.current = Date.now();
      finishedRef.current = false;
      inflightRef.current = null;
      setPhase("playing");
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "No se pudo preparar la partida.");
      setPhase("idle");
    }
  }, [classroomId]);

  // Reloj de la partida.
  useEffect(() => {
    if (phase !== "playing" || !game) return;
    const endsAt = startedAtRef.current + game.duration_seconds * 1000;
    const id = window.setInterval(() => {
      const left = Math.max(0, endsAt - Date.now());
      setRemainingMs(left);
      if (left === 0) finish(game);
    }, TICK_MS);
    return () => window.clearInterval(id);
  }, [phase, game, finish]);

  // Pasa a la siguiente pregunta tras mostrar el resultado confirmado por el servidor.
  useEffect(() => {
    if (feedback?.correct == null || !game) return;
    const id = window.setTimeout(() => {
      setFeedback(null);
      if (index + 1 >= game.questions.length) {
        finish(game);
      } else {
        setIndex(index + 1);
        questionStartRef.current = Date.now();
      }
    }, FEEDBACK_MS);
    return () => window.clearTimeout(id);
  }, [feedback, game, index, finish]);

  const answer = useCallback(
    (choice: 0 | 1) => {
      if (phase !== "playing" || feedback || !game) return;
      const question = game.questions[index];
      if (!question) return;
      const responseMs = Date.now() - questionStartRef.current;
      const body: QuickGameAnswer = { question_id: question.id, choice_index: choice, response_ms: responseMs };
      setFeedback({ chosen: choice, correct: null, gained: 0 });

      const request = answerQuickGame(game.game_id, body)
        .then(({ correct }) => {
          if (finishedRef.current) return;
          const prev = statsRef.current;
          const combo = correct ? prev.combo + 1 : 0;
          const gained = correct ? scoreForAnswer(responseMs, combo) : 0;
          const next: Stats = {
            points: prev.points + gained,
            correct: prev.correct + (correct ? 1 : 0),
            combo,
            bestCombo: Math.max(prev.bestCombo, combo),
            answers: [...prev.answers, body],
          };
          statsRef.current = next;
          setStats(next);
          setFeedback({ chosen: choice, correct, gained });
        })
        .catch((err: unknown) => {
          // Sin confirmación del servidor no se puede seguir: se cierra la partida con lo que ya se guardó.
          if (finishedRef.current) return;
          setError(err instanceof ApiRequestError ? err.message : "Se perdió la conexión durante la partida.");
          setFeedback(null);
          finish(game);
        });
      inflightRef.current = request;
    },
    [phase, feedback, game, index, finish],
  );

  return {
    phase,
    game,
    question: game?.questions[index] ?? null,
    index,
    remainingMs,
    stats,
    feedback,
    result,
    error,
    start,
    answer,
  };
}
