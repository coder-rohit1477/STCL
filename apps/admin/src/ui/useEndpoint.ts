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
 *
 * A **failed** poll tick behaves the same way: see `reduceFailure`.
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

/**
 * What a failed read should do to what is already on screen.
 *
 * Split out as a pure function because it encodes a judgement, not plumbing:
 * **data already being read is not thrown away because a later read failed.**
 *
 * A background poll tick that fails used to replace the whole dashboard with an
 * error panel, so one network blip mid-demo discarded every figure on it. Now a
 * failure with data present keeps the data and reports the failure *alongside*
 * it; only a failure with nothing yet to show takes over the screen.
 */
export function reduceFailure<T>(
  previous: Load<T>,
  message: string,
): { load: Load<T>; staleError: string | null } {
  if (previous.status === "ready") return { load: previous, staleError: message };
  return { load: { status: "error", message }, staleError: null };
}

export interface Endpoint<T> {
  load: Load<T>;
  /** When the data was last read — so a stale panel is visible, not silent. */
  lastRead: Date | null;
  /**
   * Set when a re-read failed but earlier data is still on screen. The screen
   * shows this next to the data rather than instead of it.
   */
  staleError: string | null;
  refresh: () => Promise<void>;
}

/**
 * @param fetcher  the call to make. Re-runs whenever this identity changes, so
 *                 wrap it in `useCallback` with the filters it depends on.
 * @param pollMs   re-read interval. Omit for a screen that does not need one.
 */
export function useEndpoint<T>(fetcher: () => Promise<T>, pollMs?: number): Endpoint<T> {
  // One state object, not three: `load` and `staleError` are decided together by
  // `reduceFailure`, and splitting them would let a render see one updated and
  // the other not.
  const [state, setState] = useState<{
    load: Load<T>;
    lastRead: Date | null;
    staleError: string | null;
  }>({ load: { status: "loading" }, lastRead: null, staleError: null });

  // Guards against a response for a previous filter landing after a newer one:
  // only the most recent call is allowed to write state.
  const generation = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++generation.current;
    try {
      const data = await fetcher();
      if (mine !== generation.current) return;
      // A successful read also clears any earlier complaint about staleness.
      setState({ load: { status: "ready", data }, lastRead: new Date(), staleError: null });
    } catch (caught: unknown) {
      if (mine !== generation.current) return;
      const message = describeError(caught);
      setState((previous) => ({
        ...reduceFailure(previous.load, message),
        lastRead: previous.lastRead,
      }));
    }
  }, [fetcher]);

  useEffect(() => {
    // The rule cannot see that every state write in `refresh` happens *after*
    // `await fetcher()`, so nothing is set synchronously inside this effect.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh();
    if (!pollMs) return;
    const timer = setInterval(() => void refresh(), pollMs);
    return () => clearInterval(timer);
  }, [refresh, pollMs]);

  return {
    load: state.load,
    lastRead: state.lastRead,
    staleError: state.staleError,
    refresh,
  };
}
