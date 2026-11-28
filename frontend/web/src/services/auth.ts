import type { AuthResult, AuthService, AuthUser, MeResponse, Profile, Role } from "../types/auth.ts";
import { ApiRequestError, apiFetch } from "./api.ts";
import {
  AccountsError,
  exchangeOAuthCode,
  getOAuthLink,
  revokeSession,
  signInWithEmail,
  signUpWithEmail,
} from "./foundathyon.ts";
import { clearTokens, getTokens, saveTokens } from "./session.ts";
import type { Tokens } from "./session.ts";

/** Los accesos de demostración solo existen si `VITE_DEMO_MODE=true`. No tienen token: no pueden llamar al backend. */
export const isDemoMode = import.meta.env.VITE_DEMO_MODE === "true";

const DEMO_KEY = "synapz.demo-role";
const EMAIL_KEY = "synapz.email";

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Perfiles de demostración. */
const DEMO_PROFILES: Record<Role, Profile & { email: string }> = {
  student: { id: "me", role: "student", full_name: "Alex Ramírez", email: "alex@demo.synapz" },
  teacher: { id: "t-laura", role: "teacher", full_name: "Laura Méndez", email: "laura@demo.synapz" },
};

function demoUser(role: Role): AuthUser {
  return { ...DEMO_PROFILES[role], demo: true };
}

function isRole(value: string | null): value is Role {
  return value === "student" || value === "teacher";
}

function displayName(me: MeResponse, email: string): string {
  return me.full_name.trim() || email.split("@")[0] || "";
}

async function loadUser(email: string): Promise<AuthUser> {
  const me = await apiFetch<MeResponse>("/api/me");
  return { id: me.id, role: me.role, full_name: displayName(me, email), email, demo: false };
}

function messageFor(err: unknown): string {
  if (err instanceof AccountsError || err instanceof ApiRequestError) return err.message;
  return "No se pudo completar el acceso. Inténtalo de nuevo.";
}

/** Guarda los tokens y obtiene el perfil del backend. Si el backend falla, no deja una sesión a medias. */
async function startSession(tokens: Tokens, email: string): Promise<AuthResult> {
  saveTokens(tokens);
  localStorage.removeItem(DEMO_KEY);
  if (email) localStorage.setItem(EMAIL_KEY, email);
  try {
    return { ok: true, user: await loadUser(email) };
  } catch (err) {
    clearTokens();
    return { ok: false, message: messageFor(err) };
  }
}

/** Si Foundathyon regresó con `?code=…&provider=…`, cambia el código por tokens y limpia la URL. */
async function completeOAuthRedirect(): Promise<AuthResult | null> {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("code");
  if (!code || !params.get("provider")) return null;
  window.history.replaceState({}, "", window.location.pathname);
  try {
    return await startSession(await exchangeOAuthCode(code), "");
  } catch (err) {
    return { ok: false, message: messageFor(err) };
  }
}

/** Resultado de un acceso por Google que falló, para mostrarlo en la pantalla de inicio. */
let pendingOAuthError: string | null = null;
export function takeOAuthError(): string | null {
  const message = pendingOAuthError;
  pendingOAuthError = null;
  return message;
}

const realAuthService: AuthService = {
  async getCurrentUser() {
    const oauth = await completeOAuthRedirect();
    if (oauth) {
      if (oauth.ok) return oauth.user;
      pendingOAuthError = oauth.message;
      return null;
    }
    if (getTokens()) {
      try {
        return await loadUser(localStorage.getItem(EMAIL_KEY) ?? "");
      } catch (err) {
        if (err instanceof ApiRequestError && err.code === "UNAUTHORIZED") clearTokens();
        return null;
      }
    }
    const stored = isDemoMode ? localStorage.getItem(DEMO_KEY) : null;
    return isRole(stored) ? demoUser(stored) : null;
  },

  async signInWithPassword(email, password): Promise<AuthResult> {
    try {
      return await startSession(await signInWithEmail(email, password), email);
    } catch (err) {
      return { ok: false, message: messageFor(err) };
    }
  },

  async signUpWithPassword(email, password): Promise<AuthResult> {
    try {
      const tokens = await signUpWithEmail(email, password);
      if (!tokens) {
        return { ok: false, message: "Te enviamos un código de verificación al correo. Verifícalo e inicia sesión." };
      }
      return await startSession(tokens, email);
    } catch (err) {
      return { ok: false, message: messageFor(err) };
    }
  },

  async signInWithGoogle() {
    try {
      window.location.assign(await getOAuthLink("google"));
      return undefined;
    } catch (err) {
      return { ok: false, message: messageFor(err) };
    }
  },

  async signInDemo(role): Promise<AuthResult> {
    if (!isDemoMode) return { ok: false, message: "El modo demostración está desactivado." };
    await delay(250);
    clearTokens();
    localStorage.setItem(DEMO_KEY, role);
    return { ok: true, user: demoUser(role) };
  },

  async signOut() {
    const tokens = getTokens();
    clearTokens();
    localStorage.removeItem(DEMO_KEY);
    localStorage.removeItem(EMAIL_KEY);
    if (tokens) await revokeSession(tokens.refresh_token);
  },
};

export const authService: AuthService = realAuthService;
