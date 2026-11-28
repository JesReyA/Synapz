import type { ReactNode } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { authService } from "../services/auth.ts";
import { getAccounts, onSessionExpired } from "../services/session.ts";
import type { AuthResult, AuthUser, Role } from "../types/auth.ts";
import { AuthContext } from "./authContextValue.ts";
import type { AuthContextValue } from "./authContextValue.ts";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback((result: AuthResult) => {
    if (result.ok) {
      setUser(result.user);
      setError(null);
    } else if (result.message) {
      setError(result.message);
    }
  }, []);

  // Al abrir la app: recupera la sesión del SDK (o la demo) y carga el perfil con `GET /api/me`.
  useEffect(() => {
    let active = true;
    void authService.getCurrentUser().then((result) => {
      if (!active) return;
      apply(result);
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [apply]);

  // Eventos del componente `<accounts-sign-in>`: al iniciar sesión se carga el perfil; al cerrarla se vuelve al login.
  useEffect(() => {
    const accounts = getAccounts();
    if (!accounts) return;
    const offIn = accounts.on("signed-in", () => {
      void authService.getCurrentUser().then(apply);
    });
    const offOut = accounts.on("signed-out", () => {
      setUser((current) => (current && !current.demo ? null : current));
    });
    const offError = accounts.on("error", ({ error: detail }) => {
      if (detail?.message) setError(detail.message);
    });
    return () => {
      offIn();
      offOut();
      offError();
    };
  }, [apply]);

  // El backend respondió 401: se cerró la sesión del SDK y se vuelve al login.
  useEffect(
    () =>
      onSessionExpired(() => {
        setUser(null);
        setError("Tu sesión expiró. Inicia sesión de nuevo.");
      }),
    [],
  );

  const signInDemo = useCallback(async (role: Role) => apply(await authService.signInDemo(role)), [apply]);

  const signOut = useCallback(async () => {
    await authService.signOut();
    setUser(null);
    setError(null);
  }, []);

  const canSwitchRole = user?.demo === true;

  const switchDemoRole = useCallback(async () => {
    if (!user?.demo) return;
    apply(await authService.signInDemo(user.role === "teacher" ? "student" : "teacher"));
  }, [user, apply]);

  const value = useMemo<AuthContextValue>(
    () => ({ user, role: user?.role ?? null, loading, error, signInDemo, signOut, switchDemoRole, canSwitchRole }),
    [user, loading, error, signInDemo, signOut, switchDemoRole, canSwitchRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
