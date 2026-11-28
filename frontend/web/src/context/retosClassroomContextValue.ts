import { createContext } from "react";

/** Aula cuyo ranking y duelo rápido se muestran en Retos. `null` si el alumno aún no está en ningún aula. */
export const RetosClassroomContext = createContext<string | null>(null);
