"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  apiFetch,
  onTokenChange,
  refreshAccessToken,
  setAccessToken,
} from "./api";
import type { Me, TokenResponse } from "./types";

type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  user: Me | null;
  status: AuthStatus;
  login: (username: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");

  const loadMe = useCallback(async (): Promise<Me> => {
    const me = await apiFetch<Me>("/me");
    setUser(me);
    setStatus("authenticated");
    return me;
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function restore() {
      const restored = await refreshAccessToken();
      if (cancelled) return;
      if (!restored) {
        setStatus("anonymous");
        return;
      }
      try {
        const me = await apiFetch<Me>("/me");
        if (cancelled) return;
        setUser(me);
        setStatus("authenticated");
      } catch {
        if (cancelled) return;
        setAccessToken(null);
        setUser(null);
        setStatus("anonymous");
      }
    }

    void restore();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    // Si una renovación falla (sesión revocada, usuario desactivado o cambio de
    // rol), el token se limpia y la UI debe volver al login en lugar de quedar
    // "autenticada" mostrando errores 401.
    return onTokenChange((token) => {
      if (token === null) {
        setUser(null);
        setStatus("anonymous");
      }
    });
  }, []);

  const login = useCallback(
    async (username: string, password: string) => {
      const tokens = await apiFetch<TokenResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      setAccessToken(tokens.access_token);
      return loadMe();
    },
    [loadMe],
  );

  const logout = useCallback(async () => {
    try {
      await apiFetch<void>("/auth/logout", { method: "POST" });
    } catch {
      // La sesión local debe cerrarse aunque el backend no responda.
    } finally {
      setAccessToken(null);
      setUser(null);
      setStatus("anonymous");
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, login, logout }),
    [user, status, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth debe usarse dentro de AuthProvider");
  return context;
}
