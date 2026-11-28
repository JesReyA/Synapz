import { useContext } from "react";
import { RetosClassroomContext } from "../context/retosClassroomContextValue.ts";

export function useRetosClassroom(): string | null {
  return useContext(RetosClassroomContext);
}
