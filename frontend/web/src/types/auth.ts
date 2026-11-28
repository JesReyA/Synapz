/**
 * Tipos de sesión y roles. `Role`, `Profile` y `MeResponse` reflejan API_CONTRACT.md (§0, §3 y tabla `profiles`).
 */

export type Role = "teacher" | "student";

/** Fila de `profiles` que necesita la app para decidir el layout. */
export interface Profile {
  id: string;
  role: Role;
  full_name: string;
}

/** `GET /api/me` y `PATCH /api/me` (API_CONTRACT.md §3). */
export interface MeResponse extends Profile {
  interests: Record<string, unknown>;
  onboarding_completed: boolean;
}

/** Campos editables de `PATCH /api/me`. El rol no se puede cambiar desde el cliente. */
export interface MeUpdate {
  full_name?: string;
  interests?: Record<string, unknown>;
  onboarding_completed?: boolean;
}

export interface AuthUser extends Profile {
  /** Vacío si el correo no se conoce (por ejemplo, tras entrar con Google). */
  email: string;
  /** Sesión de demostración (sin token): habilita el interruptor de rol y no puede llamar al backend. */
  demo: boolean;
}

export type AuthResult = { ok: true; user: AuthUser } | { ok: false; message: string };

/**
 * Contrato del servicio de autenticación. La implementación real usa Foundathyon Accounts para iniciar sesión
 * y `GET /api/me` del backend para obtener el rol.
 */
export interface AuthService {
  getCurrentUser: () => Promise<AuthUser | null>;
  signInWithPassword: (email: string, password: string) => Promise<AuthResult>;
  signUpWithPassword: (email: string, password: string) => Promise<AuthResult>;
  /** Redirige al navegador a Google. No vuelve: al regresar, `getCurrentUser` completa el acceso. */
  signInWithGoogle: () => Promise<{ ok: false; message: string } | undefined>;
  signInDemo: (role: Role) => Promise<AuthResult>;
  signOut: () => Promise<void>;
}
