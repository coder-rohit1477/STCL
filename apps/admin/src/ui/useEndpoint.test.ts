/** What a failed read does to what is already on screen.
 *
 * Found in real-browser verification: a single failed background poll tick used
 * to replace the whole dashboard with an error panel, discarding eighteen live
 * figures the admin was reading. `reduceFailure` is the rule that fixed it, and
 * these are the tests that keep it fixed.
 */

import { describe, expect, it } from "vitest";
import { describeError, reduceFailure, type Load } from "./useEndpoint";
import { ApiError, NetworkError } from "../api/client";

interface Rows {
  rows: number;
}

const READY: Load<Rows> = { status: "ready", data: { rows: 18 } };
const LOADING: Load<Rows> = { status: "loading" };
const FAILED: Load<Rows> = { status: "error", message: "an earlier failure" };

const MESSAGE = "Could not reach the backend. Is the Django server running?";

describe("reduceFailure", () => {
  it("keeps data that is already on screen", () => {
    const next = reduceFailure(READY, MESSAGE);

    expect(next.load).toEqual(READY);
    expect(next.load.status).toBe("ready");
  });

  it("reports the failure alongside the data rather than instead of it", () => {
    const next = reduceFailure(READY, MESSAGE);

    expect(next.staleError).toBe(MESSAGE);
  });

  it("does not mutate the previous state", () => {
    const previous: Load<Rows> = { status: "ready", data: { rows: 18 } };

    reduceFailure(previous, MESSAGE);

    expect(previous).toEqual({ status: "ready", data: { rows: 18 } });
  });

  it("takes over the screen when there is nothing yet to show", () => {
    const next = reduceFailure(LOADING, MESSAGE);

    expect(next.load).toEqual({ status: "error", message: MESSAGE });
    // No banner: the error panel *is* the screen, so a banner would duplicate it.
    expect(next.staleError).toBeNull();
  });

  it("replaces an earlier error with the newer one", () => {
    const next = reduceFailure(FAILED, MESSAGE);

    expect(next.load).toEqual({ status: "error", message: MESSAGE });
    expect(next.staleError).toBeNull();
  });

  it("survives repeated failures without losing the data", () => {
    let state: Load<Rows> = READY;
    for (let attempt = 0; attempt < 5; attempt += 1) {
      const next: { load: Load<Rows>; staleError: string | null } = reduceFailure(
        state,
        `failure ${attempt}`,
      );
      state = next.load;
      expect(next.staleError).toBe(`failure ${attempt}`);
    }

    expect(state).toEqual(READY);
  });
});

describe("describeError", () => {
  it("names an unreachable backend distinctly", () => {
    expect(describeError(new NetworkError())).toContain("Could not reach the backend");
  });

  it("prefers the backend's own wording", () => {
    const error = new ApiError(400, "bad", { detail: "That alert is already resolved." });

    expect(describeError(error)).toBe("That alert is already resolved.");
  });

  it("falls back to a per-status sentence", () => {
    expect(describeError(new ApiError(403, "forbidden"))).toBe("You are not allowed to do that.");
  });

  it("never leaks a raw thrown value", () => {
    expect(describeError({ secret: "token" })).toBe("Something went wrong.");
    expect(describeError("<html>500</html>")).toBe("Something went wrong.");
  });
});
