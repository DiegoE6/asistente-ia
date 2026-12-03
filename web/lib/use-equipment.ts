"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "./api";
import type { Equipment } from "./types";

// Caché en memoria: el mismo equipo aparece en varios turnos y tarjetas; se pide una sola vez.
const cache = new Map<string, Promise<Equipment | null>>();

function lookup(sourceId: string, code: string): Promise<Equipment | null> {
  const key = `${sourceId}/${code}`;
  let request = cache.get(key);
  if (!request) {
    request = apiFetch<Equipment>(`/v1/fuentes/${sourceId}/equipos/${encodeURIComponent(code)}`).catch(() => null);
    cache.set(key, request);
  }
  return request;
}

/** El primer código de la lista que existe como equipo en la base (o null). */
export function useEquipment(sourceId: string | null | undefined, codes: string[]): Equipment | null {
  const [found, setFound] = useState<{ key: string; equipment: Equipment | null } | null>(null);
  const key = sourceId ? `${sourceId}|${codes.join(",")}` : "";

  useEffect(() => {
    if (!sourceId || codes.length === 0) return;
    let active = true;
    (async () => {
      for (const code of codes.slice(0, 3)) {
        const equipment = await lookup(sourceId, code);
        if (equipment) {
          if (active) setFound({ key, equipment });
          return;
        }
      }
      if (active) setFound({ key, equipment: null });
    })();
    return () => {
      active = false;
    };
    // `key` resume sourceId y codes; así el efecto no se repite por un arreglo nuevo con lo mismo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return found?.key === key ? found.equipment : null;
}
