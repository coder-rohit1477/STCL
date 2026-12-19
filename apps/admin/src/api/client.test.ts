/** The API client: the stored session, error shaping, and refresh-on-401.
 *
 * These are the parts of the panel that decide whether an admin stays signed in
 * for a whole demo or gets bounced to the sign-in screen halfway through.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  apiGet,
  apiPost,
  clearSession,
  getAccessToken,
  getStoredUser,
  NetworkError,
  setSessionExpiredHandler,
  storeSession,
  type SessionUser,
} from "./client";

const ADMIN: SessionUser = {
  public_id: "aaaaaaaa-0000-0000-0000-000000000000",
  phone: "+919000000303",
  email: "",
  full_name: "Asha Menon",
  role: "ADMIN",
  is_phone_verified: true,
  created_at: "2026-08-01T10:00:00Z",
};

/** A minimal in-memory localStorage — vitest runs in node, which has none. */
function installStorage(): void {
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
    removeItem: (key: string) => void store.delete(key),
    clear: () => store.clear(),
  });
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  installStorage();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setSessionExpiredHandler(null);
});

describe("the stored session", () => {
  it("round-trips the token and the user", () => {
    storeSession({ access: "access-1", refresh: "refresh-1", user: ADMIN });

    expect(getAccessToken()).toBe("access-1");
    expect(getStoredUser()?.full_name).toBe("Asha Menon");
  });

  it("clears everything on sign-out", () => {
    storeSession({ access: "access-1", refresh: "refresh-1", user: ADMIN });

    clearSession();

    expect(getAccessToken()).toBeNull();
    expect(getStoredUser()).toBeNull();
  });

  it("survives a browser that denies storage", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("denied");
      },
      removeItem: () => {
        throw new Error("denied");
      },
    });

    // No throw: the session simply does not persist.
    expect(() => storeSession({ access: "a", refresh: "r", user: ADMIN })).not.toThrow();
    expect(getAccessToken()).toBeNull();
  });

  it("ignores a corrupted stored user rather than crashing the panel", () => {
    localStorage.setItem("stcl.admin.user", "{not json");

    expect(getStoredUser()).toBeNull();
  });
});

describe("requests", () => {
  it("sends the bearer token", async () => {
    storeSession({ access: "access-1", refresh: "refresh-1", user: ADMIN });
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);

    await apiGet("/admin/dashboard/");

    const [, init] = fetchMock.mock.calls[0];
    expect((init.headers as Headers).get("Authorization")).toBe("Bearer access-1");
  });

  it("posts a JSON body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    await apiPost("/admin/drivers/x/reject/", { reason: "Unreadable." });

    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ reason: "Unreadable." });
  });

  it("raises the backend's own message on a 400", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(400, { detail: "That alert is already resolved." })),
    );

    await expect(apiPost("/sos/x/resolve/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError && error.userMessage === "That alert is already resolved.",
    );
  });

  it("finds a message inside a field error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(400, { reason: ["Say why, so the driver knows."] })),
    );

    await expect(apiPost("/admin/drivers/x/reject/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError && error.userMessage === "Say why, so the driver knows.",
    );
  });

  it("falls back to a per-status message when the body has none", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 403 })));

    await expect(apiGet("/admin/dashboard/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError && error.userMessage === "You are not allowed to do that.",
    );
  });

  it("explains a rate limit even when the body carries no message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 429 })));

    await expect(apiGet("/admin/dashboard/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError &&
        error.userMessage === "Too many attempts. Please wait a minute and try again.",
    );
  });

  it("shows the server's own rate-limit wording when it sends one", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          jsonResponse(429, { detail: "Too many attempts. Please try again in 42 seconds." }),
        ),
    );

    await expect(apiGet("/admin/dashboard/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError &&
        error.userMessage === "Too many attempts. Please try again in 42 seconds.",
    );
  });

  it("never surfaces a raw HTML error page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("<html>Server Error</html>", { status: 500 })),
    );

    await expect(apiGet("/admin/dashboard/")).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof ApiError && !error.userMessage.includes("<html>"),
    );
  });

  it("reports an unreachable backend distinctly from a rejected request", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    await expect(apiGet("/admin/dashboard/")).rejects.toBeInstanceOf(NetworkError);
  });
});

describe("refresh on 401", () => {
  it("swaps the refresh token for a new access token and retries once", async () => {
    storeSession({ access: "stale", refresh: "refresh-1", user: ADMIN });

    const fetchMock = vi
      .fn()
      // 1. the original call, with the stale token
      .mockResolvedValueOnce(jsonResponse(401, { detail: "Token expired" }))
      // 2. the refresh
      .mockResolvedValueOnce(jsonResponse(200, { access: "fresh" }))
      // 3. the retry
      .mockResolvedValueOnce(jsonResponse(200, { students: { total: 24 } }));
    vi.stubGlobal("fetch", fetchMock);

    const body = await apiGet<{ students: { total: number } }>("/admin/dashboard/");

    expect(body.students.total).toBe(24);
    expect(getAccessToken()).toBe("fresh");
    const [, retryInit] = fetchMock.mock.calls[2];
    expect((retryInit.headers as Headers).get("Authorization")).toBe("Bearer fresh");
  });

  it("gives up and signs the admin out when the refresh is also rejected", async () => {
    storeSession({ access: "stale", refresh: "refresh-1", user: ADMIN });
    const expired = vi.fn();
    setSessionExpiredHandler(expired);

    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(jsonResponse(401, {}))
        .mockResolvedValueOnce(jsonResponse(401, {})),
    );

    await expect(apiGet("/admin/dashboard/")).rejects.toBeInstanceOf(ApiError);
    expect(expired).toHaveBeenCalledOnce();
    expect(getAccessToken()).toBeNull();
  });

  it("does not attempt a refresh when there is no refresh token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(401, {}));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiGet("/admin/dashboard/")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("leaves a 403 alone — that is an authorisation answer, not an expiry", async () => {
    storeSession({ access: "access-1", refresh: "refresh-1", user: ADMIN });
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(403, {}));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiGet("/admin/dashboard/")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(getAccessToken()).toBe("access-1");
  });
});
