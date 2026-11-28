import type { ReactNode } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { authService, takeOAuthError } from "../services/auth.ts";
import { SESSION_EXPIRED_EVENT } from "../services/session.ts";
import type { AuthResult, AuthUser, Role } from "../types/auth.ts";
import { AuthContext } from "./authContextValue.ts";
import type { AuthContextValue } from "./authContextValue.ts";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void authService.getCurrentUser().then((current) => {
      if (!active) return;
      setUser(current);
      setError(takeOAuthError());
      setLoading(false);
    });
    // La sesión no se pudo renovar (el refresh token expiró o se revocó): vuelve al inicio de sesión.
    const onExpired = () => {
      setUser(null);
      setError("Tu sesión expiró. Inicia sesión de nuevo.");
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => {
      active = false;
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    };
  }, []);

  const apply = useCallback((result: AuthResult) => {
    if (result.ok) {
      setUser(result.user);
      setError(null);
    } else {
      setError(result.message);
    }
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => apply(await authService.signInWithPassword(email, password)),
    [apply],
  );

  const signUp = useCallback(
    async (email: string, password: string) => apply(await authService.signUpWithPassword(email, password)),
    [apply],
  );

  const signInWithGoogle = useCallback(async () => {
    const failed = await authService.signInWithGoogle();
    if (failed) setError(failed.message);
  }, []);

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
    () => ({ user, role: user?.role ?? null, loading, error, signIn, signUp, signInWithGoogle, signInDemo, signOut, switchDemoRole, canSwitchRole }),
    [user, loading, error, signIn, signUp, signInWithGoogle, signInDemo, signOut, switchDemoRole, canSwitchRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
