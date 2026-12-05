"use client";

import { useCallback } from "react";
import type { PeriodQuery } from "../config/ranking-filters";
import { ApiError } from "../services/api";
import { getPointDetail, pointDetailQueryKey } from "../services/puntos";
import { useCachedQuery } from "./useCachedQuery";
import { useSession } from "./useSession";

const NO_SESSION = new ApiError("Se requiere una sesión municipal válida.", { status: 401, code: "SESION_REQUERIDA" });

export function usePointDetail(id: number | null, period?: PeriodQuery | null) {
  const { session } = useSession();
  const load = useCallback(() => session && id !== null && period !== null ? getPointDetail(id, { session }, period) : Promise.reject(NO_SESSION), [id, period, session]);
  const state = useCachedQuery(id !== null && period !== null && session ? pointDetailQueryKey(id, period) : null, load, session ?? undefined);
  if (id === null) return { ...state, status: "invalid-id" as const, data: null, error: null };
  if (period === null) return { ...state, status: "invalid-period" as const, data: null, error: null };
  if (!session) return { ...state, status: "unauthenticated" as const, data: null, error: NO_SESSION };
  if (state.status === "error") {
    const status = state.error.status === 401 ? "unauthenticated" : state.error.status === 403 ? "forbidden" : state.error.code === "SIN_INDICE_DISPONIBLE" ? "unscored" : state.error.status === 404 ? "not-found" : "error";
    return { ...state, status } as const;
  }
  return state;
}
