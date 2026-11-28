/**
 * Tipos de sesión y roles. `Role` y `Profile` reflejan API_CONTRACT.md (§0, tabla `profiles` y `GET /api/me`).
 */

export type Role = "teacher" | "student";

/** Respuesta de `GET /api/me`: el perfil sincronizado en `public.profiles`. */
export interface Profile {
  id: string;
  role: Role;
  full_name: string;
  interests: Record<string, unknown>;
  onboarding_completed: boolean;
}

export interface AuthUser extends Profile {
  /** Sesión de demostración (sin token real): habilita el interruptor de rol. */
  demo: boolean;
}

export type AuthResult = { ok: true; user: AuthUser } | { ok: false; message: string };

/** Servicio de autenticación con Foundathyon Auth. La implementación está en `services/auth.ts`. */
export interface AuthService {
  /** Perfil de la sesión activa (SDK de Foundathyon + `GET /api/me`) o de la demo guardada. */
  getCurrentUser: () => Promise<AuthResult>;
  signInDemo: (role: Role) => Promise<AuthResult>;
  signOut: () => Promise<void>;
}
