import type { components } from "../types/api.generated";
import type { Session } from "../types/session";
import { ApiError, apiRequest, type AuthenticatedRequestOptions } from "./api";
import { invalidateQueryGroup } from "./query-cache";

export type Weights = components["schemas"]["PonderacionesScoringDto"];
export type WeightsUpdate = components["schemas"]["PonderacionesUpdateRequest"];
export const weightKeys = ["w_severidad", "w_frecuencia", "w_tendencia", "w_contexto"] as const;
export type WeightKey = (typeof weightKeys)[number];
type WeightValues = Record<WeightKey, number | null>;

const confirmations = new WeakMap<Session, Weights>();

export function getConfirmedWeights(session: Session | null) {
  return session && !session.signal.aborted ? confirmations.get(session) : undefined;
}

export function sameScoringWeights(left: WeightValues, right: WeightValues) {
  return weightKeys.every((key) => left[key] === right[key]);
}

function validateWeightsResponse(value: Weights): Weights {
  if (!value || typeof value.version !== "string" || !value.version.trim() ||
    typeof value.fecha_calibracion !== "string" || !Number.isFinite(Date.parse(value.fecha_calibracion)) ||
    !Number.isFinite(value.suma_pesos) ||
    weightKeys.some((key) => !Number.isFinite(value[key]) || value[key] < 0 || value[key] > 1) ||
    (value.descripcion_cambio != null && typeof value.descripcion_cambio !== "string")) {
    throw new ApiError("El servicio devolvió una configuración de ponderaciones no válida.", {
      status: 200, code: "PONDERACIONES_INVALIDAS",
    });
  }
  return value;
}

export function getWeights(
  options: AuthenticatedRequestOptions,
): Promise<Weights> {
  return apiRequest<Weights>("/api/v1/factores/ponderaciones", {
    auth: "required",
    session: options.session,
    signal: options.signal,
    timeoutMs: options.timeoutMs,
  }).then(validateWeightsResponse);
}

export async function updateWeights(
  weights: WeightsUpdate,
  options: AuthenticatedRequestOptions,
): Promise<Weights> {
  const confirmed = await apiRequest<Weights>("/api/v1/factores/ponderaciones", {
    method: "PUT",
    body: weights,
    auth: "required",
    session: options.session,
    signal: options.signal,
    timeoutMs: options.timeoutMs,
  }).then(validateWeightsResponse);
  // Conservar la confirmación del servicio solo para la sesión que calibró.
  confirmations.set(options.session, confirmed);
  invalidateQueryGroup("ranking", options.session);
  invalidateQueryGroup("point-detail", options.session);
  invalidateQueryGroup("risk-points");
  return confirmed;
}
