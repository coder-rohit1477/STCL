/** The signed-in session, for whichever role signed in.
 *
 * The panel keeps the token and who it belongs to; it does **not** decide what
 * that user may do. Every screen's authority comes from the backend refusing or
 * allowing the call — hiding a button is a courtesy, not a control, and the
 * role below only picks which shell to render.
 *
 * Signing in is two calls rather than one. `/auth/token/` returns a token pair
 * and nothing else, so `/auth/me/` is what supplies the user — including the
 * role. That is deliberate: the role comes from the backend rather than being
 * inferred from which form was used.
 *
 * `/admin/login/` is not used here. It refuses a non-admin before issuing a
 * token, so a student could never sign in through it. Moving off it costs
 * nothing, because `IsAdminRole` guards every admin endpoint regardless of
 * which endpoint minted the token.
 *
 * The context itself and `useSession` live in `sessionContext.ts`.
 */

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  ApiError,
  clearSession,
  endSession,
  fetchMe,
  getAccessToken,
  getStoredUser,
  NetworkError,
  obtainTokens,
  setAccessToken,
  setSessionExpiredHandler,
  storeSession,
  type SessionUser,
} from "../api/client";
import { SessionContext, type SessionValue } from "./sessionContext";

export function SessionProvider({ children }: { children: ReactNode }) {
  // Restored from storage on first render, so a reload does not sign the admin
  // out mid-demo. A token that has actually expired is caught on the first call.
  const [user, setUser] = useState<SessionUser | null>(() =>
    getAccessToken() ? getStoredUser() : null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const signOut = useCallback(() => {
    endSession(); // revokes the refresh token on the server too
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
      const tokens = await obtainTokens(phone, password);
      // The access token has to be stored before `/auth/me/`, because that call
      // is authenticated like any other and reads it from storage.
      setAccessToken(tokens.access);
      const me = await fetchMe();
      storeSession({ access: tokens.access, refresh: tokens.refresh, user: me });
      setUser(me);
      return true;
    } catch (caught: unknown) {
      // A token that was issued but whose owner could not be read leaves a
      // half-established session. Clear it rather than leave a token behind
      // with no user attached to it.
      clearSession();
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
