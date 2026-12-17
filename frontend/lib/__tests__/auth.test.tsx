import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "../api";
import { AuthProvider, useAuth } from "../auth";

const ME = {
  id: "user-1",
  username: "ana.support",
  role: "support_agent",
  permissions: ["chat:use"],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function Probe() {
  const { user, status, login, logout } = useAuth();
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="user">{user?.username ?? "none"}</span>
      <button type="button" onClick={() => void login("ana.support", "secret")}>
        login
      </button>
      <button type="button" onClick={() => void logout()}>
        logout
      </button>
    </div>
  );
}

function renderProvider() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

describe("AuthProvider", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("queda anonymous si no hay sesión al restaurar", async () => {
    fetchMock.mockImplementation(async () =>
      jsonResponse({ code: "AUTH_REQUIRED", message: "sin sesión" }, 401),
    );

    renderProvider();

    expect(screen.getByTestId("status")).toHaveTextContent("loading");
    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("anonymous"),
    );
    expect(screen.getByTestId("user")).toHaveTextContent("none");
  });

  it("restaura la sesión con la cookie de refresco", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return jsonResponse({ access_token: "token-restored" });
      }
      if (url.endsWith("/me")) {
        return jsonResponse(ME);
      }
      throw new Error(`URL inesperada: ${url}`);
    });

    renderProvider();

    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    );
    expect(screen.getByTestId("user")).toHaveTextContent("ana.support");
  });

  it("inicia sesión y carga el usuario", async () => {
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return jsonResponse(
          { code: "AUTH_REQUIRED", message: "sin sesión" },
          401,
        );
      }
      if (url.endsWith("/auth/login") && init?.method === "POST") {
        return jsonResponse({
          access_token: "token-login",
          token_type: "bearer",
          expires_in: 900,
          user: { id: "user-1", username: "ana.support", role: "support_agent" },
        });
      }
      if (url.endsWith("/me")) {
        return jsonResponse(ME);
      }
      throw new Error(`URL inesperada: ${url}`);
    });

    const user = userEvent.setup();
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("anonymous"),
    );

    await user.click(screen.getByRole("button", { name: "login" }));

    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    );
    expect(screen.getByTestId("user")).toHaveTextContent("ana.support");
    const loginCall = fetchMock.mock.calls.find(([input]) =>
      String(input).endsWith("/auth/login"),
    );
    expect(loginCall?.[1]?.body).toBe(
      JSON.stringify({ username: "ana.support", password: "secret" }),
    );
  });

  it("vuelve a anonymous cuando el token se limpia por un refresco fallido", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return jsonResponse({ access_token: "token-restored" });
      }
      if (url.endsWith("/me")) {
        return jsonResponse(ME);
      }
      throw new Error(`URL inesperada: ${url}`);
    });

    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    );

    act(() => {
      setAccessToken(null);
    });

    expect(screen.getByTestId("status")).toHaveTextContent("anonymous");
    expect(screen.getByTestId("user")).toHaveTextContent("none");
  });

  it("cierra sesión localmente aunque el backend falle", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return jsonResponse({ access_token: "token-restored" });
      }
      if (url.endsWith("/me")) {
        return jsonResponse(ME);
      }
      if (url.endsWith("/auth/logout")) {
        return jsonResponse({ code: "INTERNAL_ERROR", message: "fallo" }, 500);
      }
      throw new Error(`URL inesperada: ${url}`);
    });

    const user = userEvent.setup();
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    );

    await user.click(screen.getByRole("button", { name: "logout" }));

    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("anonymous"),
    );
    expect(screen.getByTestId("user")).toHaveTextContent("none");
  });
});
