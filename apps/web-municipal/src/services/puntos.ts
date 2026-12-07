import type { PeriodQuery } from "../config/ranking-filters";
import type { operations } from "../types/api.generated";
import { ApiError, apiRequest, type AuthenticatedRequestOptions } from "./api";
import { normalizePointDetail, type PointDetail } from "./point-detail-response";
import { queryKey, readCachedQuery } from "./query-cache";

type PointId =
  operations["getDetallePuntoTecnico"]["parameters"]["path"]["id_punto"];
export type { PointDetail } from "./point-detail-response";

export function pointDetailQueryKey(idPunto: PointId, period?: PeriodQuery) {
  // La partición permite invalidar el histórico y los períodos de un mismo punto.
  return queryKey("point-detail", period, idPunto);
}

export async function getPointDetail(
  idPunto: PointId,
  options: AuthenticatedRequestOptions,
  period?: PeriodQuery,
): Promise<PointDetail> {
  if (!Number.isSafeInteger(idPunto) || idPunto < 1) {
    throw new ApiError("El identificador del punto debe ser un entero positivo válido.", { status: 400, code: "PUNTO_ID_INVALIDO" });
  }
  return readCachedQuery(pointDetailQueryKey(idPunto, period), options, async (signal) => {
    const response = await apiRequest<unknown>(
      `/api/v1/puntos/${encodeURIComponent(String(idPunto))}`,
      {
        auth: "required",
        query: period,
        session: options.session,
        signal,
        timeoutMs: options.timeoutMs,
      },
    );
    return normalizePointDetail(response, idPunto);
  });
}
