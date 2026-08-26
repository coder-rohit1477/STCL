/** Runtime configuration, read from Vite env vars (see .env.example). */

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000/api/v1";

export const config = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE_URL,
} as const;
