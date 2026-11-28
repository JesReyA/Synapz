import { useEffect, useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { AdaptiveLessonView } from "../components/classes/AdaptiveLessonView.tsx";
import { ClassCard } from "../components/classes/ClassCard.tsx";
import { InterestProfileModal } from "../components/classes/InterestProfileModal.tsx";
import { JoinClassModal } from "../components/classes/JoinClassModal.tsx";
import { SyllabusTopicList } from "../components/classes/SyllabusTopicList.tsx";
import type { useStudentClasses } from "../hooks/useStudentClasses.ts";
import { fetchInterestProfile, joinClassroom, saveInterestProfile } from "../services/classroomsApi.ts";
import type {
  FeynTopicContext,
  InterestProfile,
  JoinClassResult,
  SyllabusTopic,
} from "../types/classes.ts";

type Dialog = "none" | "join" | "profile-edit" | "profile-onboarding";

interface MisClasesPageProps {
  onExplainToFeyn: (context: FeynTopicContext) => void;
  classesState: ReturnType<typeof useStudentClasses>;
}

export function MisClasesPage({ onExplainToFeyn, classesState }: MisClasesPageProps) {
  const { classes, loading, error, addClass } = classesState;
  const [profile, setProfile] = useState<InterestProfile | null>(null);
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [openTopicId, setOpenTopicId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>("none");

  // El aula elegida; si no se ha elegido ninguna (o ya no existe), la primera.
  const selectedId = classes.some((c) => c.id === pickedId) ? pickedId : (classes[0]?.id ?? null);
  const selected = classes.find((c) => c.id === selectedId) ?? null;
  const openTopic: SyllabusTopic | null = selected?.topics.find((t) => t.id === openTopicId) ?? null;

  useEffect(() => {
    let active = true;
    fetchInterestProfile()
      .then((loaded) => {
        if (active) setProfile(loaded);
      })
      .catch(() => undefined); // Sin perfil guardado, el alumno puede crearlo desde «Editar mi perfil».
    return () => {
      active = false;
    };
  }, []);

  function selectClass(id: string) {
    setPickedId(id);
    setOpenTopicId(null);
  }

  async function joinClass(code: string): Promise<JoinClassResult> {
    const result = await joinClassroom(
      code,
      classes.map((c) => c.id),
    );
    if (result.ok) {
      addClass(result.classroom);
      selectClass(result.classroom.id);
      // Si el alumno aún no tiene perfil de aprendizaje, se le pide al unirse a su primera aula.
      if (profile === null) setDialog("profile-onboarding");
      else setDialog("none");
    }
    return result;
  }

  async function saveProfile(next: InterestProfile) {
    // Si falla, el modal muestra el error y se queda abierto para reintentar.
    setProfile(await saveInterestProfile(next));
    setDialog("none");
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
          Tus aulas ({classes.length})
        </h2>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setDialog("profile-edit")}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:outline-none dark:border-[#2A3347] dark:text-slate-200 dark:hover:bg-white/5"
          >
            <Pencil className="size-3.5" strokeWidth={1.75} />
            Editar mi perfil de aprendizaje
          </button>
          <button
            type="button"
            onClick={() => setDialog("join")}
            className="inline-flex items-center gap-1.5 rounded-full bg-blue-500 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-600 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 focus-visible:outline-none"
          >
            <Plus className="size-3.5" strokeWidth={2} />
            Unirme a un aula
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">
          {error}
        </p>
      )}

      {loading ? (
        <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
          Cargando tus aulas…
        </p>
      ) : classes.length === 0 ? (
        <p className="rounded-3xl border border-dashed border-slate-300 p-10 text-center text-sm text-slate-600 dark:border-[#2A3347] dark:text-slate-300">
          Aún no perteneces a ningún aula. Pide el código a tu profesor y pulsa «Unirme a un aula».
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {classes.map((c) => (
            <ClassCard key={c.id} classroom={c} selected={c.id === selectedId} onSelect={selectClass} />
          ))}
        </div>
      )}

      {selected && openTopic && (
        <AdaptiveLessonView
          key={openTopic.id}
          classroom={selected}
          topic={openTopic}
          profile={profile}
          onBack={() => setOpenTopicId(null)}
          onExplainToFeyn={onExplainToFeyn}
        />
      )}
      {selected && !openTopic && (
        <SyllabusTopicList classroom={selected} onOpenTopic={(t) => setOpenTopicId(t.id)} />
      )}

      {dialog === "join" && <JoinClassModal onClose={() => setDialog("none")} onJoin={joinClass} />}
      {(dialog === "profile-edit" || dialog === "profile-onboarding") && (
        <InterestProfileModal
          initial={profile}
          mode={dialog === "profile-onboarding" ? "onboarding" : "edit"}
          dismissible={profile !== null}
          onSave={saveProfile}
          onClose={() => setDialog("none")}
        />
      )}
    </>
  );
}
