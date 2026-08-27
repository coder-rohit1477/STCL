/** One hook for "fetch this, poll it, tell me what happened".
 *
 * Every data screen in the panel has the same three states and the same need to
 * re-read while the admin watches. Putting that here means no screen reinvents
 * the loading flag, and a polling interval is one argument rather than an
 * effect each screen writes for itself.
 *
 * `loading` is the *initial* state and nothing ever returns to it. A filter
 * change or a poll tick keeps the rows already on screen until the new ones
 * arrive, so switching tabs does not blank the table the admin is reading —
 * `lastRead` is what tells them how fresh it is.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, NetworkError } from "../api/client";

export type Load<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "error"; message: string };

export function describeError(caught: unknown): string {
  if (caught instanceof NetworkError) {
    return "Could not reach the backend. Is the Django server running?";
  }
  if (caught instanceof ApiError) return caught.userMessage;
  return "Something went wrong.";
}

export interface Endpoint<T> {
  load: Load<T>;
  /** When the data was last read — so a stale panel is visible, not silent. */
  lastRead: Date | null;
  refresh: () => Promise<void>;
}

/**
 * @param fetcher  the call to make. Re-runs whenever this identity changes, so
 *                 wrap it in `useCallback` with the filters it depends on.
 * @param pollMs   re-read interval. Omit for a screen that does not need one.
 */
export function useEndpoint<T>(fetcher: () => Promise<T>, pollMs?: number): Endpoint<T> {
  const [load, setLoad] = useState<Load<T>>({ status: "loading" });
  const [lastRead, setLastRead] = useState<Date | null>(null);
  // Guards against a response for a previous filter landing after a newer one:
  // only the most recent call is allowed to write state.
  const generation = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++generation.current;
    try {
      const data = await fetcher();
      if (mine !== generation.current) return;
      setLoad({ status: "ready", data });
      setLastRead(new Date());
    } catch (caught: unknown) {
      if (mine !== generation.current) return;
      setLoad({ status: "error", message: describeError(caught) });
    }
  }, [fetcher]);

  useEffect(() => {
    // The rule cannot see that every `setLoad` in `refresh` happens *after*
    // `await fetcher()`, so nothing is set synchronously inside this effect.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh();
    if (!pollMs) return;
    const timer = setInterval(() => void refresh(), pollMs);
    return () => clearInterval(timer);
  }, [refresh, pollMs]);

  return { load, lastRead, refresh };
}
