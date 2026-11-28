import type { FormEvent } from "react";
import { useState } from "react";
import { Loader2, Plus } from "lucide-react";
import { ApiRequestError } from "../../services/api.ts";
import { createStrategy } from "../../services/reportsApi.ts";
import type { TeacherTopic } from "../../types/teacher.ts";

const FIELD =
  "h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-900 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:outline-none dark:border-[#2A3347] dark:bg-[#161E30] dark:text-white";

interface StrategyFormProps {
  classroomId: string;
  topics: TeacherTopic[];
  /** Se llama cuando la estrategia ya quedó guardada, para recargar el reporte. */
  onCreated: () => void;
}

const today = () => new Date().toISOString().slice(0, 10);

/** Registra una estrategia aplicada. Catorce días después, el reporte mide si cambió el promedio. */
export function StrategyForm({ classroomId, topics, onCreated }: StrategyFormProps) {
  const [description, setDescription] = useState("");
  const [topicId, setTopicId] = useState("");
  const [date, setDate] = useState(today);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || !description.trim() || !date) return;
    setBusy(true);
    setNotice(null);
    try {
      await createStrategy(classroomId, {
        description: description.trim(),
        // Mediodía UTC evita que la zona horaria mueva la fecha elegida al día anterior.
        applied_at: `${date}T12:00:00Z`,
        ...(topicId ? { topic_id: topicId } : {}),
      });
      setDescription("");
      setNotice({ ok: true, text: "Estrategia registrada. Su efecto se mide 14 días después de la fecha elegida." });
      onCreated();
    } catch (err) {
      setNotice({ ok: false, text: err instanceof ApiRequestError ? err.message : "No se pudo registrar la estrategia." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Registrar estrategia"
      className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-[#222B3E] dark:bg-[#131A29] dark:shadow-none"
    >
      <header>
        <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Registrar una estrategia aplicada</h3>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Cuéntale a Synapz qué cambiaste en clase para medir si el promedio mejoró.
        </p>
      </header>
      <form onSubmit={(e) => void submit(e)} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_12rem_9rem_auto] sm:items-end">
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-300">
          Qué hiciste
          <input
            value={description}
            maxLength={500}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Explicación visual con ejemplos de videojuegos"
            className={FIELD}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-300">
          Tema
          <select value={topicId} onChange={(e) => setTopicId(e.target.value)} className={FIELD}>
            <option value="">Todo el grupo</option>
            {topics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-300">
          Fecha
          <input type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} className={FIELD} />
        </label>
        <button
          type="submit"
          disabled={busy || !description.trim() || !date}
          className="inline-flex h-10 items-center justify-center gap-1.5 rounded-full bg-blue-500 px-4 text-xs font-semibold text-white transition-colors hover:bg-blue-600 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 focus-visible:outline-none disabled:opacity-50 dark:focus-visible:ring-offset-[#131A29]"
        >
          {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Plus className="size-3.5" strokeWidth={2} />}
          Registrar
        </button>
      </form>
      <p
        role="status"
        aria-live="polite"
        className={`min-h-4 text-xs ${notice?.ok === false ? "text-rose-600 dark:text-rose-400" : "text-emerald-600 dark:text-emerald-400"}`}
      >
        {notice?.text}
      </p>
    </section>
  );
}
