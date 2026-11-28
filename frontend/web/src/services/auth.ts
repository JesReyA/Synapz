import type { AuthResult, AuthService, AuthUser, Profile, Role } from "../types/auth.ts";
import { API_URL, apiFetch } from "./api.ts";
import { clearToken, getToken } from "./session.ts";

/** Los accesos de demostración solo existen si `VITE_DEMO_MODE=true`. */
export const isDemoMode = import.meta.env.VITE_DEMO_MODE === "true";

/** Llave publicable de Foundathyon (pública por diseño). `index.html` la pasa al SDK `accounts.js`. */
export const isAuthConfigured = String(import.meta.env.VITE_FOUNDATHYON_PUBLISHABLE_KEY ?? "").trim() !== "";

const DEMO_KEY = "synapz.demo-role";
const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function parseProfile(data: unknown): Profile | null {
  if (!isRecord(data) || typeof data.id !== "string" || typeof data.full_name !== "string") return null;
  if (data.role !== "teacher" && data.role !== "student") return null;
  return {
    id: data.id,
    role: data.role,
    full_name: data.full_name,
    interests: isRecord(data.interests) ? data.interests : {},
    onboarding_completed: data.onboarding_completed === true,
  };
}

/** `GET /api/me` con el token del SDK. El backend crea el perfil en `public.profiles` en el primer acceso. */
async function loadProfile(): Promise<AuthResult> {
  if (!API_URL) return { ok: false, message: "Falta configurar VITE_API_URL." };
  let response: Response;
  try {
    response = await apiFetch("/api/me");
  } catch {
    return { ok: false, message: "No pude conectar con el servidor. Revisa tu conexión." };
  }
  if (response.status === 401) return { ok: false, message: "Tu sesión no es válida. Inicia sesión de nuevo." };
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    console.error(`GET ${API_URL}/api/me falló: HTTP ${response.status}. Cuerpo: ${text}`);
    const detail = (() => {
      try {
        const body: unknown = JSON.parse(text);
        return isRecord(body) && isRecord(body.detail) ? body.detail.message : undefined;
      } catch {
        return undefined;
      }
    })();
    const reason = typeof detail === "string" && detail ? ` ${detail}` : "";
    return { ok: false, message: `No se pudo cargar tu perfil (error ${response.status}).${reason}` };
  }
  const profile = parseProfile(await response.json());
  if (!profile) return { ok: false, message: "El servidor devolvió un perfil inesperado." };
  return { ok: true, user: { ...profile, demo: false } };
}

/* ---------- Modo demostración (sin token real) ---------- */

const DEMO_PROFILES: Record<Role, Profile> = {
  student: { id: "me", role: "student", full_name: "Alex Ramírez", interests: {}, onboarding_completed: true },
  teacher: { id: "t-laura", role: "teacher", full_name: "Laura Méndez", interests: {}, onboarding_completed: true },
};

function demoUser(role: Role): AuthUser {
  return { ...DEMO_PROFILES[role], demo: true };
}

function isRole(value: string | null): value is Role {
  return value === "student" || value === "teacher";
}

/**
 * Autenticación con el componente embebido de Foundathyon (`<accounts-sign-in>`).
 * El SDK maneja el inicio de sesión; aquí solo se carga el perfil del backend con su token.
 */
export const authService: AuthService = {
  async getCurrentUser(): Promise<AuthResult> {
    if (await getToken()) {
      localStorage.removeItem(DEMO_KEY);
      return loadProfile();
    }
    const stored = isDemoMode ? localStorage.getItem(DEMO_KEY) : null;
    return isRole(stored) ? { ok: true, user: demoUser(stored) } : { ok: false, message: "" };
  },

  async signInDemo(role): Promise<AuthResult> {
    if (!isDemoMode) return { ok: false, message: "El modo demostración está desactivado." };
    await delay(250);
    await clearToken();
    localStorage.setItem(DEMO_KEY, role);
    return { ok: true, user: demoUser(role) };
  },

  async signOut() {
    await clearToken();
    localStorage.removeItem(DEMO_KEY);
  },
};
