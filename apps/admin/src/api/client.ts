/** Typed fetch wrapper for the STCL backend.
 *
 * Holds the base URL, the stored session, JWT header injection and consistent
 * error shaping. One thing it deliberately does *not* hold: any notion of what
 * an admin is allowed to do. Authorisation is the backend's job — this file only
 * carries the token the backend issued.
 */

import { config } from "../config";

const ACCESS_TOKEN_KEY = "stcl.admin.accessToken";
const REFRESH_TOKEN_KEY = "stcl.admin.refreshToken";
const USER_KEY = "stcl.admin.user";

export class ApiError extends Error {
  readonly status: number;
  readonly body?: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }

  /** The backend's own wording where there is some, else a line per status. */
  get userMessage(): string {
    const fromBody = messageFromBody(this.body);
    if (fromBody) return fromBody;

    if (this.status === 401) return "Your session has expired. Please sign in again.";
    if (this.status === 403) return "You are not allowed to do that.";
    if (this.status === 404) return "That was not found.";
    if (this.status === 409) return "That is no longer possible — refresh and try again.";
    if (this.status === 429) return "Too many attempts. Please wait a minute and try again.";
    if (this.status >= 500) return "The STCL server had a problem. Please try again.";
    return "Something went wrong. Please try again.";
  }
}

/** Pull a readable message out of a DRF error body, whatever shape it took. */
function messageFromBody(body: unknown): string | null {
  if (typeof body === "string" && body.trim()) return body;
  if (Array.isArray(body) && body.length > 0) return messageFromBody(body[0]);
  if (body && typeof body === "object") {
    const record = body as Record<string, unknown>;
    for (const key of ["detail", "non_field_errors"]) {
      const found = messageFromBody(record[key]);
      if (found) return found;
    }
    for (const value of Object.values(record)) {
      const found = messageFromBody(value);
      if (found) return found;
    }
  }
  return null;
}

/** Thrown when the backend could not be reached at all. */
export class NetworkError extends Error {
  constructor(cause?: unknown) {
    super("Could not reach the STCL backend.");
    this.name = "NetworkError";
    this.cause = cause;
  }
}

// --- Stored session ---------------------------------------------------------
//
// localStorage rather than a cookie: the panel and the API are separate origins
// in development, and a bearer token is what the backend already accepts.
// A private-mode browser denies storage, so every accessor is guarded and the
// session simply does not persist across a reload.

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Nothing to do — the session lives for this page only.
  }
}

/** The signed-in user, whatever their role.
 *
 * Exactly the payload `GET /auth/me/` returns, which is also exactly the object
 * `/admin/login/` nests under `user` — so one shape serves both sign-in paths
 * and the stored session needs no variant.
 */
export interface SessionUser {
  public_id: string;
  phone: string;
  email: string;
  full_name: string;
  role: string;
  is_phone_verified: boolean;
  created_at: string;
}

export const getAccessToken = () => read(ACCESS_TOKEN_KEY);
export const setAccessToken = (token: string | null) => write(ACCESS_TOKEN_KEY, token);

export function getStoredUser(): SessionUser | null {
  const raw = read(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as SessionUser;
  } catch {
    return null;
  }
}

export function storeSession(session: {
  access: string;
  refresh: string;
  user: SessionUser;
}): void {
  write(ACCESS_TOKEN_KEY, session.access);
  write(REFRESH_TOKEN_KEY, session.refresh);
  write(USER_KEY, JSON.stringify(session.user));
}

export function clearSession(): void {
  write(ACCESS_TOKEN_KEY, null);
  write(REFRESH_TOKEN_KEY, null);
  write(USER_KEY, null);
}

/** Sign out: forget the session here and revoke it on the server.
 *
 * The local session goes first and unconditionally, so signing out never
 * waits on the network. The revocation is best effort: offline, the refresh
 * token simply expires on its own. `keepalive` lets it finish even if the
 * page is closed right after.
 */
export function endSession(): void {
  const refresh = read(REFRESH_TOKEN_KEY);
  clearSession();
  if (!refresh) return;
  try {
    fetch(`${config.apiBaseUrl}/auth/logout/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    // fetch itself unavailable: nothing more to do.
  }
}

// --- Requests ---------------------------------------------------------------

/** Called when a request fails 401 and no refresh could save it. */
let onSessionExpired: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  onSessionExpired = handler;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  try {
    return await fetch(`${config.apiBaseUrl}${path}`, { ...init, headers });
  } catch (cause) {
    throw new NetworkError(cause);
  }
}

/** The refresh in flight, shared by every request that hit a 401 meanwhile. */
let refreshing: Promise<boolean> | null = null;

/** Swap the stored refresh token for a new pair. True if it worked.
 *
 * Refresh tokens are single use: the backend retires each one it accepts and
 * treats a retired token coming back as theft. So a screen that fires five
 * requests which all 401 together must refresh **once**, and every request
 * waits for that one answer.
 */
function refreshAccessToken(): Promise<boolean> {
  refreshing ??= doRefresh().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function doRefresh(): Promise<boolean> {
  const refresh = read(REFRESH_TOKEN_KEY);
  if (!refresh) return false;

  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
    });
  } catch {
    return false;
  }

  if (!response.ok) {
    // Another tab of this panel shares the storage and may have rotated the
    // token while this request was in flight; if so its new pair is already
    // stored and this tab can simply use it.
    const now = read(REFRESH_TOKEN_KEY);
    return now !== null && now !== refresh;
  }

  const body = (await response.json()) as { access?: string; refresh?: string };
  if (!body.access) return false;
  // Signed out while the refresh was in flight: do not resurrect the session.
  if (read(REFRESH_TOKEN_KEY) !== refresh) return read(REFRESH_TOKEN_KEY) !== null;
  write(ACCESS_TOKEN_KEY, body.access);
  // The backend rotates: the token just sent is now retired.
  if (body.refresh) write(REFRESH_TOKEN_KEY, body.refresh);
  return true;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response = await send(path, init);

  // A JWT expires quietly. Try the refresh token once before giving up, so a
  // panel left open over a long demo does not bounce the admin to sign-in.
  if (response.status === 401 && (await refreshAccessToken())) {
    response = await send(path, init);
  }

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      // A non-JSON body (an HTML error page) is never shown to the user.
      body = null;
    }
  }

  if (!response.ok) {
    if (response.status === 401) {
      clearSession();
      onSessionExpired?.();
    }
    throw new ApiError(
      response.status,
      `${init.method ?? "GET"} ${path} failed with ${response.status}`,
      body,
    );
  }
  return body as T;
}

export const apiGet = <T>(path: string) => apiRequest<T>(path);

export const apiPost = <T>(path: string, payload?: unknown) =>
  apiRequest<T>(path, {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });

// --- Foundation endpoints ---------------------------------------------------

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "ok" | "unreachable";
  demo_mode: boolean;
  contract_version: string;
  integrations: Record<"maps" | "payments" | "push", "configured" | "demo">;
}

export const fetchHealth = () => apiRequest<HealthResponse>("/health/");

/** Who the current token belongs to, including the role that picks a shell.
 *
 * `/auth/token/` returns only the token pair, so this is the second half of
 * signing in. It is also the backend telling us the role rather than the panel
 * inferring one, which is the only source that can be trusted.
 */
export const fetchMe = () => apiRequest<SessionUser>("/auth/me/");

/** Exchange credentials for a token pair. Public, and role-agnostic.
 *
 * Deliberately not `/admin/login/`: that endpoint refuses a non-admin before
 * issuing anything, so a student could never sign in through it. Nothing is
 * lost by using this one — every admin endpoint is gated by `IsAdminRole` on
 * the server, whichever endpoint minted the token.
 */
export const obtainTokens = (phone: string, password: string) =>
  apiRequest<{ access: string; refresh: string }>("/auth/token/", {
    method: "POST",
    body: JSON.stringify({ phone: phone.trim(), password }),
  });
