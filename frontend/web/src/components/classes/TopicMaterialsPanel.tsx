import { useEffect, useState } from "react";
import { ExternalLink, FileText, Loader2, Presentation } from "lucide-react";
import { isRealId, listTopicMaterials } from "../../lib/storageApi.ts";
import type { TopicMaterial } from "../../lib/storageApi.ts";
import type { SyllabusTopic } from "../../types/classes.ts";

type State =
  | { status: "loading" }
  | { status: "ready"; files: TopicMaterial[] }
  | { status: "error"; message: string };

function formatSize(bytes: number): string {
  if (bytes <= 0) return "";
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Materiales del profesor para el tema. Los abre con URLs firmadas que emite el backend (vigencia de 1 h). */
export function TopicMaterialsPanel({ topic }: { topic: SyllabusTopic }) {
  const real = isRealId(topic.id);
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    if (!real) return;
    const controller = new AbortController();
    listTopicMaterials(topic.id, controller.signal)
      .then((res) => setState({ status: "ready", files: res.files }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setState({ status: "error", message: err instanceof Error ? err.message : "No se pudieron cargar los materiales." });
      });
    return () => controller.abort();
  }, [topic.id, real]);

  // Temas de demostración: no hay archivos en Storage, solo la metadata del mock (sin enlace).
  const files: TopicMaterial[] = real
    ? state.status === "ready"
      ? state.files
      : []
    : topic.materials.map((m) => ({
        id: m.id,
        filename: m.filename,
        mime: m.kind === "pptx" ? "pptx" : "pdf",
        chars: 0,
        size: 0,
        url: null,
      }));

  return (
    <section aria-label="Materiales del profesor" className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Materiales de tu profesor</h3>
      {real && state.status === "loading" && (
        <p className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <Loader2 className="size-4 animate-spin" /> Cargando materiales…
        </p>
      )}
      {real && state.status === "error" && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {state.message}
        </p>
      )}
      {(!real || state.status === "ready") &&
        (files.length === 0 ? (
          <p className="text-xs text-slate-500 dark:text-slate-400">Tu profesor aún no ha subido material.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {files.map((f) => {
              const Icon = f.mime.includes("presentation") || f.mime === "pptx" ? Presentation : FileText;
              const size = formatSize(f.size);
              return (
                <li
                  key={f.id}
                  className="flex items-center justify-between gap-3 rounded-xl bg-slate-100 px-3 py-2 text-xs text-slate-700 dark:bg-white/5 dark:text-slate-300"
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <Icon className="size-4 shrink-0" strokeWidth={1.75} />
                    <span className="truncate">{f.filename}</span>
                    {size && <span className="shrink-0 text-slate-400 dark:text-slate-500">· {size}</span>}
                  </span>
                  {f.url ? (
                    <a
                      href={f.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex shrink-0 items-center gap-1 rounded-full bg-blue-50 px-3 py-1 font-semibold text-blue-600 hover:bg-blue-100 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:outline-none dark:bg-[#1B2438] dark:text-blue-100"
                    >
                      Abrir <ExternalLink className="size-3" strokeWidth={2} />
                    </a>
                  ) : real ? (
                    <span className="shrink-0 text-orange-600 dark:text-amber-400">No disponible</span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        ))}
    </section>
  );
}
