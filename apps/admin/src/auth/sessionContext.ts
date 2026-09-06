/** The session context and the hook that reads it.
 *
 * Separate from `session.tsx` so that file exports only a component — which is
 * what keeps hot reloading working for the whole panel.
 */

import { createContext, useContext } from "react";
import type { SessionUser } from "../api/client";

export interface SessionValue {
  user: SessionUser | null;
  isSignedIn: boolean;
  busy: boolean;
  error: string | null;
  signIn: (phone: string, password: string) => Promise<boolean>;
  signOut: () => void;
}

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (value === null) throw new Error("useSession must be used inside a SessionProvider");
  return value;
}
