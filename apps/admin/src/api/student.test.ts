/** The student API surface: which URL the portal asks for, and what it does
 *  with what comes back.
 *
 * Two properties matter most here.
 *
 * **No identifier ever reaches a URL.** Every student endpoint is a view of the
 * caller, so a path or query string carrying a student id would be a bug with
 * security consequences. Each call is pinned to an exact path with no query.
 *
 * **A `null` is not an error.** `assignment: null` and `statement: null` are
 * how the backend says "no cab yet" and "not billed yet"; parsing either as a
 * failure would show a student an error page for an ordinary state.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./client";
import {
  fetchCurrentFee,
  fetchStudentCommute,
  fetchStudentFees,
  fetchStudentProfile,
} from "./student";

const BASE = "http://127.0.0.1:8000/api/v1";

let fetchMock: ReturnType<typeof vi.fn>;
let stored: Record<string, string>;

function requestedUrl(call = 0): string {
  return String(fetchMock.mock.calls[call][0]).replace(BASE, "");
}

function requestInit(call = 0): RequestInit {
  return fetchMock.mock.calls[call][1] as RequestInit;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  stored = { "stcl.admin.accessToken": "test-access-token" };
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored[key] ?? null,
    setItem: (key: string, value: string) => {
      stored[key] = value;
    },
    removeItem: (key: string) => {
      delete stored[key];
    },
  });
  // A fresh Response per call: a body can only be read once, so returning the
  // same object twice makes the second read throw.
  fetchMock = vi.fn().mockImplementation(() => Promise.resolve(jsonResponse({})));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

// --- paths ------------------------------------------------------------------

describe("endpoint paths", () => {
  it("asks for the profile at the self-service path", async () => {
    await fetchStudentProfile();
    expect(requestedUrl()).toBe("/student/profile/");
  });

  it("asks for the commute at the self-service path", async () => {
    await fetchStudentCommute();
    expect(requestedUrl()).toBe("/student/commute/");
  });

  it("asks for the fee list at the self-service path", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse([])));
    await fetchStudentFees();
    expect(requestedUrl()).toBe("/student/fees/");
  });

  it("asks for the current fee at its own path", async () => {
    await fetchCurrentFee();
    expect(requestedUrl()).toBe("/student/fees/current/");
  });

  it("reads, never writes", async () => {
    await fetchStudentProfile();
    await fetchStudentCommute();
    await fetchCurrentFee();
    for (const call of fetchMock.mock.calls) {
      const init = call[1] as RequestInit | undefined;
      expect(init?.method ?? "GET").toBe("GET");
      expect(init?.body).toBeUndefined();
    }
  });
});

describe("no identifier ever reaches a URL", () => {
  it("sends no query string on any student call", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse([])));
    await fetchStudentProfile();
    await fetchStudentCommute();
    await fetchStudentFees();
    await fetchCurrentFee();

    for (let call = 0; call < fetchMock.mock.calls.length; call += 1) {
      expect(requestedUrl(call)).not.toContain("?");
      expect(requestedUrl(call)).not.toContain("=");
    }
  });

  it("sends no uuid or numeric id in any path", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse([])));
    await fetchStudentProfile();
    await fetchStudentCommute();
    await fetchStudentFees();
    await fetchCurrentFee();

    const uuid = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;
    for (let call = 0; call < fetchMock.mock.calls.length; call += 1) {
      expect(requestedUrl(call)).not.toMatch(uuid);
      expect(requestedUrl(call)).not.toMatch(/\/\d+\//);
    }
  });

  it("takes no arguments that could become a path segment", () => {
    expect(fetchStudentProfile).toHaveLength(0);
    expect(fetchStudentCommute).toHaveLength(0);
    expect(fetchStudentFees).toHaveLength(0);
    expect(fetchCurrentFee).toHaveLength(0);
  });
});

describe("authentication", () => {
  it("attaches the bearer token", async () => {
    await fetchStudentProfile();
    const headers = new Headers(requestInit().headers);
    expect(headers.get("Authorization")).toBe("Bearer test-access-token");
  });

  it("retries once through the refresh endpoint on a 401", async () => {
    stored["stcl.admin.refreshToken"] = "test-refresh-token";
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ detail: "expired" }, 401))
      .mockResolvedValueOnce(jsonResponse({ access: "fresh-access-token" }))
      .mockResolvedValueOnce(jsonResponse({ university_id: "MUJ0001" }));

    const profile = await fetchStudentProfile();

    expect(requestedUrl(1)).toBe("/auth/token/refresh/");
    expect(profile.university_id).toBe("MUJ0001");
    expect(stored["stcl.admin.accessToken"]).toBe("fresh-access-token");
  });

  it("replays the original request after a successful refresh", async () => {
    stored["stcl.admin.refreshToken"] = "test-refresh-token";
    fetchMock
      .mockResolvedValueOnce(jsonResponse({}, 401))
      .mockResolvedValueOnce(jsonResponse({ access: "fresh" }))
      .mockResolvedValueOnce(jsonResponse({ assignment: null }));

    await fetchStudentCommute();

    expect(requestedUrl(0)).toBe("/student/commute/");
    expect(requestedUrl(2)).toBe("/student/commute/");
  });

  it("clears the session when a 401 survives the refresh", async () => {
    stored["stcl.admin.refreshToken"] = "test-refresh-token";
    fetchMock
      .mockResolvedValueOnce(jsonResponse({}, 401))
      .mockResolvedValueOnce(jsonResponse({}, 401))
      .mockResolvedValueOnce(jsonResponse({}, 401));

    await expect(fetchStudentProfile()).rejects.toBeInstanceOf(ApiError);
    expect(stored["stcl.admin.accessToken"]).toBeUndefined();
  });

  it("does not attempt a refresh when there is no refresh token", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({}, 401)));
    await expect(fetchStudentProfile()).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("errors", () => {
  it("surfaces the backend's own wording on a 403", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        jsonResponse({ detail: "No student profile is attached to this account." }, 403),
      ),
    );
    await expect(fetchStudentProfile()).rejects.toMatchObject({
      status: 403,
      userMessage: "No student profile is attached to this account.",
    });
  });

  it("gives a readable message on a 500", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(new Response("<html>500</html>", { status: 500 })));
    await expect(fetchStudentFees()).rejects.toMatchObject({
      status: 500,
      userMessage: "The STCL server had a problem. Please try again.",
    });
  });
});

// --- payload shapes ---------------------------------------------------------

describe("null and empty payloads are states, not failures", () => {
  it("parses a student with no cab", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ assignment: null })));
    await expect(fetchStudentCommute()).resolves.toEqual({ assignment: null });
  });

  it("parses a month with no statement, keeping the period", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse({ period: { year: 2026, month: 11 }, statement: null })),
    );
    const current = await fetchCurrentFee();
    expect(current.statement).toBeNull();
    expect(current.period).toEqual({ year: 2026, month: 11 });
  });

  it("parses an empty fee list", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse([])));
    await expect(fetchStudentFees()).resolves.toEqual([]);
  });

  it("does not throw on a statement missing breakdown blocks", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse([
        {
          id: "abc",
          period_year: 2026,
          period_month: 11,
          payable_amount: null,
          breakdown: { amounts: { base_fee: "4000.00" } },
          payments: [],
        },
      ])),
    );
    const statements = await fetchStudentFees();
    expect(statements[0].payable_amount).toBeNull();
  });

  it("does not throw on an assignment missing nested blocks", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ assignment: { pickup_sequence: 2 } })));
    const commute = await fetchStudentCommute();
    expect(commute.assignment?.pickup_sequence).toBe(2);
  });
});
