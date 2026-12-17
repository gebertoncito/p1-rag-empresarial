import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  apiFetch,
  getAccessToken,
  onTokenChange,
  refreshAccessToken,
  setAccessToken,
} from "../api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("notifica a los suscriptores cuando cambia el token", () => {
    const received: Array<string | null> = [];
    const unsubscribe = onTokenChange((token) => received.push(token));

    setAccessToken("token-1");
    setAccessToken(null);
    unsubscribe();
    setAccessToken("token-2");

    expect(received).toEqual(["token-1", null]);
    expect(getAccessToken()).toBe("token-2");
  });

  it("renueva el token y lo guarda", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ access_token: "fresh" }));

    await expect(refreshAccessToken()).resolves.toBe(true);
    expect(getAccessToken()).toBe("fresh");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("/auth/refresh");
  });

  it("reintenta una vez tras 401 para recoger la cookie rotada por otra pestaña", async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ code: "AUTH_REQUIRED", message: "no" }, 401),
      )
      .mockResolvedValueOnce(jsonResponse({ access_token: "rotated" }));

    await expect(refreshAccessToken()).resolves.toBe(true);
    expect(getAccessToken()).toBe("rotated");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("comparte una única petición de refresco entre llamadas concurrentes", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ access_token: "shared" }));

    const [first, second] = await Promise.all([
      refreshAccessToken(),
      refreshAccessToken(),
    ]);

    expect(first).toBe(true);
    expect(second).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBe("shared");
  });

  it("limpia el token si el refresco falla", async () => {
    setAccessToken("stale");
    const seen: Array<string | null> = [];
    const unsubscribe = onTokenChange((token) => seen.push(token));
    fetchMock.mockResolvedValue(
      jsonResponse({ code: "AUTH_REQUIRED", message: "no" }, 401),
    );

    await expect(refreshAccessToken()).resolves.toBe(false);
    unsubscribe();

    expect(getAccessToken()).toBeNull();
    expect(seen).toContain(null);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("envía Authorization y JSON cuando hay cuerpo", async () => {
    setAccessToken("abc");
    fetchMock.mockResolvedValueOnce(jsonResponse({ ok: true }));

    const result = await apiFetch<{ ok: boolean }>("/documents", {
      method: "POST",
      body: JSON.stringify({ title: "doc" }),
    });

    expect(result).toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(String(url)).toMatch(/\/api\/v1\/documents$/);
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe("Bearer abc");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init?.credentials).toBe("include");
  });

  it("no fuerza Content-Type en FormData", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: "1" }, 202));
    const form = new FormData();
    form.append("file", new Blob(["hola"], { type: "text/plain" }), "a.txt");

    await apiFetch("/documents", { method: "POST", body: form });

    const headers = new Headers(fetchMock.mock.calls[0]?.[1]?.headers);
    expect(headers.has("Content-Type")).toBe(false);
  });

  it("renueva y reintenta la petición original tras un 401", async () => {
    setAccessToken("expired");
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ code: "AUTH_REQUIRED", message: "token expirado" }, 401),
      )
      .mockResolvedValueOnce(jsonResponse({ access_token: "renewed" }))
      .mockResolvedValueOnce(jsonResponse({ items: [] }));

    const result = await apiFetch<{ items: unknown[] }>("/documents");

    expect(result).toEqual({ items: [] });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const retryHeaders = new Headers(fetchMock.mock.calls[2]?.[1]?.headers);
    expect(retryHeaders.get("Authorization")).toBe("Bearer renewed");
  });

  it("no intenta refrescar en rutas /auth/", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        {
          code: "INVALID_CREDENTIALS",
          message: "Credenciales inválidas.",
          request_id: "req-1",
          details: { hint: "x" },
        },
        401,
      ),
    );

    const error = await apiFetch("/auth/login", { method: "POST" }).catch(
      (caught: unknown) => caught,
    );

    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(401);
    expect(apiError.code).toBe("INVALID_CREDENTIALS");
    expect(apiError.message).toBe("Credenciales inválidas.");
    expect(apiError.requestId).toBe("req-1");
    expect(apiError.details).toEqual({ hint: "x" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("devuelve undefined en 204", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    await expect(apiFetch<void>("/documents/1", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("usa un mensaje por defecto si el error no es JSON", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response("<html>error</html>", { status: 502 }),
    );

    const error = (await apiFetch("/documents").catch(
      (caught: unknown) => caught,
    )) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
    expect(error.code).toBe("HTTP_ERROR");
    expect(error.message).toContain("502");
  });
});
