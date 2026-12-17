import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "../api";
import { useApiQuery } from "../use-api";

vi.mock("../api", () => ({
  apiFetch: vi.fn(),
  errorMessage: (error: unknown) =>
    error instanceof Error ? error.message : "error desconocido",
}));

interface Payload {
  value: string;
}

function Probe({ path }: { path: string | null }) {
  const { data, error, loading, reload } = useApiQuery<Payload>(path);
  return (
    <div>
      <span data-testid="loading">{String(loading)}</span>
      <span data-testid="data">{data ? data.value : "none"}</span>
      <span data-testid="error">{error ?? "none"}</span>
      <button type="button" onClick={reload}>
        reload
      </button>
    </div>
  );
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useApiQuery", () => {
  const mockedApiFetch = vi.mocked(apiFetch);

  beforeEach(() => {
    mockedApiFetch.mockReset();
  });

  it("no pide nada cuando path es null", () => {
    render(<Probe path={null} />);

    expect(screen.getByTestId("loading")).toHaveTextContent("false");
    expect(screen.getByTestId("data")).toHaveTextContent("none");
    expect(mockedApiFetch).not.toHaveBeenCalled();
  });

  it("carga los datos y deja de mostrar loading", async () => {
    mockedApiFetch.mockResolvedValueOnce({ value: "listo" });

    render(<Probe path="/documents" />);

    expect(screen.getByTestId("loading")).toHaveTextContent("true");
    await waitFor(() =>
      expect(screen.getByTestId("data")).toHaveTextContent("listo"),
    );
    expect(screen.getByTestId("loading")).toHaveTextContent("false");
    expect(screen.getByTestId("error")).toHaveTextContent("none");
  });

  it("muestra el error si la petición falla", async () => {
    mockedApiFetch.mockRejectedValueOnce(new Error("falló la red"));

    render(<Probe path="/documents" />);

    await waitFor(() =>
      expect(screen.getByTestId("error")).toHaveTextContent("falló la red"),
    );
    expect(screen.getByTestId("data")).toHaveTextContent("none");
    expect(screen.getByTestId("loading")).toHaveTextContent("false");
  });

  it("conserva los datos previos al recargar la misma ruta", async () => {
    mockedApiFetch.mockResolvedValueOnce({ value: "primero" });
    const second = deferred<Payload>();
    mockedApiFetch.mockReturnValueOnce(second.promise);

    const user = userEvent.setup();
    render(<Probe path="/documents" />);
    await waitFor(() =>
      expect(screen.getByTestId("data")).toHaveTextContent("primero"),
    );

    await user.click(screen.getByRole("button", { name: "reload" }));

    expect(screen.getByTestId("data")).toHaveTextContent("primero");
    expect(screen.getByTestId("loading")).toHaveTextContent("false");

    await act(async () => {
      second.resolve({ value: "segundo" });
    });
    await waitFor(() =>
      expect(screen.getByTestId("data")).toHaveTextContent("segundo"),
    );
    expect(mockedApiFetch).toHaveBeenCalledTimes(2);
  });

  it("descarta respuestas obsoletas cuando cambia la ruta", async () => {
    const first = deferred<Payload>();
    const second = deferred<Payload>();
    mockedApiFetch
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);

    const { rerender } = render(<Probe path="/documents?page=1" />);

    rerender(<Probe path="/documents?page=2" />);
    expect(screen.getByTestId("loading")).toHaveTextContent("true");

    await act(async () => {
      second.resolve({ value: "pagina-2" });
    });
    await waitFor(() =>
      expect(screen.getByTestId("data")).toHaveTextContent("pagina-2"),
    );

    await act(async () => {
      first.resolve({ value: "pagina-1-obsoleta" });
    });

    expect(screen.getByTestId("data")).toHaveTextContent("pagina-2");
  });
});
