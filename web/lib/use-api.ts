"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch, errorMessage } from "./api";

export interface ApiState<T> {
  data: T | undefined;
  error: string | null;
  /** Error HTTP (para distinguir 404 de lo demás). */
  status: number | null;
  loading: boolean;
  reload: () => void;
}

/** GET a la API con estados de carga y error. `path` null = no pedir nada todavía. */
export function useApi<T>(path: string | null): ApiState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(path !== null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    // Las actualizaciones van en la promesa (no síncronas en el efecto) para no renderizar dos veces.
    Promise.resolve()
      .then(() => {
        setLoading(true);
        return apiFetch<T>(path, { signal: controller.signal });
      })
      .then((result) => {
        setData(result);
        setError(null);
        setStatus(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(errorMessage(err));
        setStatus(err && typeof err === "object" && "status" in err ? Number(err.status) : null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [path, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, status, loading, reload };
}
