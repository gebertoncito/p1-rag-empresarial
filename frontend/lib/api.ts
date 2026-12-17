export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";

type TokenListener = (token: string | null) => void;

let accessToken: string | null = null;
const listeners = new Set<TokenListener>();

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  for (const listener of listeners) listener(token);
}

export function onTokenChange(listener: TokenListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: unknown = null,
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const data = (body ?? {}) as Record<string, unknown>;
  return new ApiError(
    response.status,
    typeof data.code === "string" ? data.code : "HTTP_ERROR",
    typeof data.message === "string"
      ? data.message
      : `La solicitud falló con estado ${response.status}.`,
    data.details ?? null,
    typeof data.request_id === "string" ? data.request_id : null,
  );
}

function performFetch(
  path: string,
  init: RequestInit,
  token: string | null,
): Promise<Response> {
  const headers = new Headers(init.headers);
  const hasBody = init.body !== undefined && init.body !== null;
  const isForm = init.body instanceof FormData;
  if (hasBody && !isForm && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
}

let refreshInFlight: Promise<boolean> | null = null;

function postRefresh(): Promise<Response> {
  return fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    credentials: "include",
  });
}

export function refreshAccessToken(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        let response = await postRefresh();
        // Otra pestaña pudo rotar la cookie justo antes de esta petición. El
        // backend responde 401 dentro de un margen de gracia sin revocar la
        // sesión; reintentamos una vez para recoger la cookie nueva.
        if (response.status === 401) {
          await new Promise((resolve) => setTimeout(resolve, 150));
          response = await postRefresh();
        }
        if (!response.ok) {
          setAccessToken(null);
          return false;
        }
        const data = (await response.json()) as { access_token?: string };
        if (!data.access_token) {
          setAccessToken(null);
          return false;
        }
        setAccessToken(data.access_token);
        return true;
      } catch {
        setAccessToken(null);
        return false;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response = await performFetch(path, init, accessToken);

  if (response.status === 401 && !path.startsWith("/auth/")) {
    const refreshed = await refreshAccessToken();
    if (refreshed) {
      response = await performFetch(path, init, accessToken);
    }
  }

  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Ocurrió un error inesperado.";
}
