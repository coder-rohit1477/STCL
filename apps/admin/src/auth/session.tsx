/** The signed-in admin session.
 *
 * The panel keeps the token and who it belongs to; it does **not** decide what
 * that admin may do. Every screen's authority comes from the backend refusing or
 * allowing the call — hiding a button is a courtesy, not a control.
 *
 * The context itself and `useSession` live in `sessionContext.ts`.
 */

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { adminLogin } from "../api/admin";
import {
  ApiError,
  clearSession,
  getAccessToken,
  getStoredUser,
  NetworkError,
  setSessionExpiredHandler,
  storeSession,
  type AdminUser,
} from "../api/client";
import { SessionContext, type SessionValue } from "./sessionContext";

export function SessionProvider({ children }: { children: ReactNode }) {
  // Restored from storage on first render, so a reload does not sign the admin
  // out mid-demo. A token that has actually expired is caught on the first call.
  const [user, setUser] = useState<AdminUser | null>(() =>
    getAccessToken() ? getStoredUser() : null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const signOut = useCallback(() => {
    clearSession();
    setUser(null);
    setError(null);
  }, []);

  // A 401 that survived a refresh attempt means the session is genuinely over.
  useEffect(() => {
    setSessionExpiredHandler(() => setUser(null));
    return () => setSessionExpiredHandler(null);
  }, []);

  const signIn = useCallback(async (phone: string, password: string) => {
    setBusy(true);
    setError(null);
    try {
      const session = await adminLogin(phone, password);
      storeSession(session);
      setUser(session.user);
      return true;
    } catch (caught: unknown) {
      if (caught instanceof NetworkError) {
        setError("Could not reach the backend. Start it with: make backend");
      } else if (caught instanceof ApiError) {
        setError(caught.userMessage);
      } else {
        setError("Sign-in failed. Please try again.");
      }
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  const value = useMemo<SessionValue>(
    () => ({ user, isSignedIn: user !== null, busy, error, signIn, signOut }),
    [user, busy, error, signIn, signOut],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
