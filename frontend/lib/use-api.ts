"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch, errorMessage } from "./api";

interface QueryEntry<T> {
  /** Path that produced the current data. */
  path: string | null;
  data: T | null;
  error: string | null;
}

/**
 * Reads a GET endpoint and keeps the last successful result while a new
 * request is in flight. Passing `null` disables the query (e.g. when the
 * current role cannot access the resource).
 */
export function useApiQuery<T>(path: string | null) {
  const [entry, setEntry] = useState<QueryEntry<T>>({
    path: null,
    data: null,
    error: null,
  });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (path === null) return;
    const target = path;
    let cancelled = false;

    async function run() {
      try {
        const data = await apiFetch<T>(target);
        if (cancelled) return;
        setEntry({ path: target, data, error: null });
      } catch (caught) {
        if (cancelled) return;
        setEntry((current) => ({
          path: target,
          data: current.path === target ? current.data : null,
          error: errorMessage(caught),
        }));
      }
    }

    void run();
    return () => {
      cancelled = true;
    };
  }, [path, version]);

  const reload = useCallback(() => {
    setVersion((value) => value + 1);
  }, []);

  const isCurrent = entry.path === path;

  return {
    data: isCurrent ? entry.data : null,
    error: isCurrent ? entry.error : null,
    loading: path !== null && !isCurrent,
    reload,
  };
}
