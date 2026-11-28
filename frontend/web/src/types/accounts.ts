/**
 * Tipos del SDK embebido de Foundathyon Auth (`accounts.js`), que expone `window.Accounts`
 * y los Web Components `<accounts-sign-in>`, `<accounts-user-button>`, etc.
 */

export interface AccountsUser {
  id: string;
  appId: string;
  sessionId: string;
  method: string;
  email?: string;
  claims: Record<string, unknown>;
}

export interface AccountsErrorDetail {
  error?: { message?: string };
}

export type AccountsUnsubscribe = () => void;

export interface AccountsSdk {
  readonly user: AccountsUser | null;
  readonly isSignedIn: boolean;
  readonly isReady: boolean;
  /** Access token vigente (el SDK lo refresca solo). `null` si no hay sesión. */
  getToken: () => Promise<string | null>;
  signOut: () => Promise<void>;
  on(event: "signed-in" | "signed-out" | "ready", listener: () => void): AccountsUnsubscribe;
  on(event: "error", listener: (detail: AccountsErrorDetail) => void): AccountsUnsubscribe;
}

declare global {
  interface Window {
    /** Definido por `accounts.js` (cargado en `index.html`). */
    Accounts?: AccountsSdk;
  }
}

/** Atributos del Web Component `<accounts-sign-in>`. */
export interface AccountsSignInAttributes {
  "after-sign-in-url"?: string;
  "after-sign-up-url"?: string;
  "sign-in-url"?: string;
  "sign-up-url"?: string;
  strategies?: string;
  mode?: string;
  layout?: string;
  theme?: "light" | "dark" | "auto";
  accent?: string;
  locale?: string;
  lang?: string;
}

declare module "react" {
  // La declaración de elementos personalizados de React solo se puede hacer ampliando `namespace JSX`.
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements {
      "accounts-sign-in": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> &
        AccountsSignInAttributes;
    }
  }
}
