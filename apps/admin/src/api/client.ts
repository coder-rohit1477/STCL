/** Minimal typed fetch wrapper for the STCL backend.
 *
 * Phase 0 keeps this deliberately small: a base URL, JWT header injection and
 * consistent error shaping. Feature-specific calls arrive in later phases.
 */

import { config } from "../config";

const ACCESS_TOKEN_KEY = "stcl.admin.accessToken";

export class ApiError extends Error {
  readonly status: number;
  readonly body?: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

export function getAccessToken(): string | null {
  try {
    return localStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string | null): void {
  try {
    if (token === null) localStorage.removeItem(ACCESS_TOKEN_KEY);
    else localStorage.setItem(ACCESS_TOKEN_KEY, token);
  } catch {
    // Private-mode browsers deny storage access; the session just won't persist.
  }
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    ...init,
    headers,
  });

  const text = await response.text();
  const body: unknown = text ? JSON.parse(text) : null;

  if (!response.ok) {
    throw new ApiError(
      response.status,
      `${init.method ?? "GET"} ${path} failed with ${response.status}`,
      body,
    );
  }
  return body as T;
}

// --- Foundation endpoints ---------------------------------------------------

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "ok" | "unreachable";
  demo_mode: boolean;
  contract_version: string;
  integrations: Record<"maps" | "payments" | "push", "configured" | "demo">;
}

export const fetchHealth = () => apiRequest<HealthResponse>("/health/");
