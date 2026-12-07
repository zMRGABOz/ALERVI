import { env } from "../config/env";
import type {
  ActualizarFichaPayload,
  FichaInspeccion,
  FotografiaFicha,
  NuevaFichaPayload,
} from "../components/FichaTerreno/types";
import type { operations } from "../types/api.generated";
import type { Session } from "../types/session";
import { ApiError, apiRequest, type AuthenticatedRequestOptions } from "./api";
import { transport } from "./transport";
import { invalidateInspectionQueries, invalidateQueryGroup, queryKey, readCachedQuery } from "./query-cache";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

export type InspectionPointSummary = { id_punto: number; total_fichas_inspeccion: number };
export type InspectionSummary = { total_fichas_inspeccion: number; puntos: InspectionPointSummary[] };

export async function getInspectionSummary(options: AuthenticatedRequestOptions): Promise<InspectionSummary> {
  return readCachedQuery(queryKey("inspection-summary"), options, async (signal) => {
    const value = await apiRequest<unknown>("/api/v1/inspections/resumen", {
      auth: "required",
      session: options.session,
      signal,
      timeoutMs: options.timeoutMs,
    });
    const ids = new Set<number>();
    let total = 0;
    if (!isRecord(value) || typeof value.total_fichas_inspeccion !== "number" ||
      !Number.isSafeInteger(value.total_fichas_inspeccion) || value.total_fichas_inspeccion < 0 ||
      !Array.isArray(value.puntos) || !value.puntos.every((point: unknown) => {
        if (!isRecord(point) || !isId(point.id_punto) || !isId(point.total_fichas_inspeccion) || ids.has(point.id_punto)) return false;
        ids.add(point.id_punto);
        total += point.total_fichas_inspeccion;
        return Number.isSafeInteger(total);
      }) || total !== value.total_fichas_inspeccion) {
      throw new ApiError("El servicio devolvió un total de inspecciones no válido. Intenta nuevamente.", {
        status: 200,
        code: "RESUMEN_INSPECCIONES_INVALIDO",
      });
    }
    const puntos: InspectionPointSummary[] = value.puntos.map((point: InspectionPointSummary) => ({
      id_punto: point.id_punto,
      total_fichas_inspeccion: point.total_fichas_inspeccion,
    }));
    puntos.sort((left, right) => right.total_fichas_inspeccion - left.total_fichas_inspeccion || left.id_punto - right.id_punto);
    return { total_fichas_inspeccion: value.total_fichas_inspeccion, puntos };
  });
}

function assertCreatedFicha(
  value: unknown,
  payload: NuevaFichaPayload,
  options: AuthenticatedRequestOptions,
): asserts value is FichaInspeccion {
  const expectedFactors = new Set(payload.factores_riesgo_ids);
  const receivedFactors = new Set<number>();
  if (
    !isRecord(value) || !isId(value.id_ficha) ||
    value.id_punto !== payload.id_punto ||
    value.id_inspector !== options.session.usuario.id_usuario ||
    value.fecha_visita !== payload.fecha_visita ||
    (payload.notas !== undefined && value.notas !== payload.notas) ||
    !Array.isArray(value.factores_riesgo) ||
    !value.factores_riesgo.every((factor: unknown) => {
      if (!isRecord(factor) || !isId(factor.id_factor) ||
        typeof factor.nombre !== "string" || !factor.nombre.trim() || typeof factor.activo !== "boolean" ||
        !expectedFactors.has(factor.id_factor) || receivedFactors.has(factor.id_factor)) return false;
      receivedFactors.add(factor.id_factor);
      return true;
    }) || receivedFactors.size !== expectedFactors.size ||
    !Array.isArray(value.fotografias) ||
    !value.fotografias.every((photo: unknown) => isRecord(photo) && isId(photo.id_foto) &&
      photo.id_ficha === value.id_ficha && typeof photo.ruta === "string" && !!photo.ruta.trim() &&
      typeof photo.url === "string" && !!photo.url.trim())
  ) {
    throw new ApiError("El servicio devolvió una ficha que no coincide con el punto, el Inspector o los datos enviados. El guardado no pudo confirmarse; consulta el historial antes de volver a enviarla.", {
      status: 201,
      code: "FICHA_RESPUESTA_INVALIDA",
    });
  }
}

export function getFichasPunto(
  idPunto: number,
  options: AuthenticatedRequestOptions,
): Promise<FichaInspeccion[]> {
  return readCachedQuery(queryKey("inspection-history", { id: idPunto }), options, (signal) => apiRequest<FichaInspeccion[]>(
    `/api/v1/puntos/${encodeURIComponent(String(idPunto))}/fichas`,
    {
      auth: "required",
      session: options.session,
      signal,
      timeoutMs: options.timeoutMs,
    },
  ));
}

type InspectionFilters = NonNullable<operations["listFichasInspeccion"]["parameters"]["query"]>;
export type InspectorHistoryQuery = Required<Pick<InspectionFilters, "id_inspector" | "limit" | "offset">>;
export type InspectorFicha = Pick<FichaInspeccion,
  "id_ficha" | "id_punto" | "id_inspector" | "nombre_interseccion" | "fecha_visita">;
type InspectorHistoryPage = { total: number; fichas: InspectorFicha[] };
type InspectorPhoto = Pick<FotografiaFicha, "id_foto"> & { url: string | null };
type InspectorFichaDetail = InspectorFicha & {
  notas: string | null;
  factores_riesgo: Pick<FichaInspeccion["factores_riesgo"][number], "id_factor" | "nombre">[];
  fotografias: InspectorPhoto[];
};

const INSPECTOR_HISTORY = "inspector-history";

export function inspectorHistoryKey({ id_inspector, limit, offset }: InspectorHistoryQuery) {
  return queryKey(INSPECTOR_HISTORY, { limit, offset }, id_inspector);
}

export function inspectorFichaKey(idInspector: number, idFicha: number) {
  return queryKey(INSPECTOR_HISTORY, { idFicha }, idInspector);
}

export function refreshInspectorHistory(session: Session, idInspector?: number) {
  invalidateQueryGroup(INSPECTOR_HISTORY, session, idInspector);
}

function invalidInspectorHistory(): never {
  throw new ApiError("El servicio devolvió datos que no coinciden con la consulta de fichas.", {
    status: 200, code: "HISTORIAL_INSPECTOR_INVALIDO",
  });
}

function inspectorFicha(value: unknown, idInspector: number): InspectorFicha {
  if (!isRecord(value)) return invalidInspectorHistory();
  const { id_ficha, id_punto, id_inspector, nombre_interseccion, fecha_visita } = value;
  if (!isId(id_ficha) || !isId(id_punto) || id_inspector !== idInspector ||
      typeof fecha_visita !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(fecha_visita) || !Number.isFinite(Date.parse(fecha_visita))) {
    return invalidInspectorHistory();
  }
  return { id_ficha, id_punto, id_inspector: idInspector, fecha_visita,
    nombre_interseccion: typeof nombre_interseccion === "string" ? nombre_interseccion.trim() : undefined };
}

async function readInspectorHistory(query: InspectorHistoryQuery, options: AuthenticatedRequestOptions): Promise<InspectorHistoryPage> {
  const value = await apiRequest<unknown>("/api/v1/inspections", { ...options, auth: "required", query });
  if (!isRecord(value) || typeof value.total !== "number" || !Number.isSafeInteger(value.total) || value.total < 0 ||
      !Array.isArray(value.fichas) || value.fichas.length > Math.min(query.limit, Math.max(0, value.total - query.offset))) {
    return invalidInspectorHistory();
  }
  // El listado conserva solo los campos de la página; las notas y la evidencia se leen por ID.
  const fichas = value.fichas.map((ficha: unknown) => inspectorFicha(ficha, query.id_inspector));
  if (new Set(fichas.map((ficha) => ficha.id_ficha)).size !== fichas.length) return invalidInspectorHistory();
  return { total: value.total, fichas };
}

export function listInspectorFichas(query: InspectorHistoryQuery, options: AuthenticatedRequestOptions): Promise<InspectorHistoryPage> {
  return readCachedQuery(inspectorHistoryKey(query), options, (signal) => readInspectorHistory(query, { ...options, signal }));
}

function photoHref(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password ? value : null;
  } catch {
    return null;
  }
}

export function getInspectorFicha(idInspector: number, idFicha: number, options: AuthenticatedRequestOptions): Promise<InspectorFichaDetail> {
  return readCachedQuery(inspectorFichaKey(idInspector, idFicha), options, async (signal) => {
    const value = await apiRequest<unknown>(`/api/v1/inspections/${idFicha}`, { ...options, auth: "required", signal });
    if (!isRecord(value)) return invalidInspectorHistory();
    const summary = inspectorFicha(value, idInspector);
    const { notas, factores_riesgo, fotografias } = value;
    if (summary.id_ficha !== idFicha || (notas != null && typeof notas !== "string") ||
        !Array.isArray(factores_riesgo) || !Array.isArray(fotografias)) return invalidInspectorHistory();
    return {
      ...summary,
      notas: notas ?? null,
      factores_riesgo: factores_riesgo.map((factor: unknown) => {
        if (!isRecord(factor) || !isId(factor.id_factor) || typeof factor.nombre !== "string" || !factor.nombre.trim()) {
          return invalidInspectorHistory();
        }
        return { id_factor: factor.id_factor, nombre: factor.nombre };
      }),
      fotografias: fotografias.map((photo: unknown) => {
        if (!isRecord(photo) || !isId(photo.id_foto) || photo.id_ficha !== idFicha) return invalidInspectorHistory();
        return { id_foto: photo.id_foto, url: photoHref(photo.url) };
      }),
    };
  });
}

export function deleteFicha(idFicha: number, options: AuthenticatedRequestOptions): Promise<void> {
  return apiRequest(`/api/v1/inspections/${idFicha}`, { ...options, auth: "required", method: "DELETE", response: "no-content" });
}

export async function checkFichaRemoval(ficha: InspectorFicha, options: AuthenticatedRequestOptions) {
  // No usar la caché: una foto visible o una página previa no acreditan el estado tras un DELETE incierto.
  const [present, { total }] = await Promise.all([
    apiRequest<unknown>(`/api/v1/inspections/${ficha.id_ficha}`, { ...options, auth: "required" }).then((value) => {
      if (inspectorFicha(value, ficha.id_inspector).id_ficha !== ficha.id_ficha) return invalidInspectorHistory();
      return true;
    }, (error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return false;
      throw error;
    }),
    readInspectorHistory({ id_inspector: ficha.id_inspector, limit: 1, offset: 0 }, options),
  ]);
  return { present, total };
}

export async function createFicha(
  payload: NuevaFichaPayload,
  options: AuthenticatedRequestOptions,
): Promise<FichaInspeccion> {
  const response = await apiRequest<unknown>("/api/v1/inspections", {
    method: "POST",
    body: payload,
    auth: "required",
    session: options.session,
    signal: options.signal,
    timeoutMs: options.timeoutMs,
  });
  invalidateInspectionQueries(options.session, payload.id_punto);
  assertCreatedFicha(response, payload, options);
  return response;
}

export async function updateFicha(
  idFicha: number,
  payload: ActualizarFichaPayload,
  options: AuthenticatedRequestOptions,
): Promise<FichaInspeccion> {
  const response = await apiRequest<FichaInspeccion>(
    `/api/v1/inspections/${encodeURIComponent(String(idFicha))}`,
    {
      method: "PATCH",
      body: payload,
      auth: "required",
      session: options.session,
      signal: options.signal,
      timeoutMs: options.timeoutMs,
    },
  );
  invalidateInspectionQueries(options.session, response.id_punto);
  return response;
}

export async function uploadFotoFicha(
  idFicha: number,
  foto: File,
  options: AuthenticatedRequestOptions,
): Promise<FotografiaFicha> {
  const formData = new FormData();
  formData.append("foto", foto);

  const url = new URL(
    `/api/v1/inspections/${encodeURIComponent(String(idFicha))}/fotos`,
    env.apiBaseUrl,
  );

  const response = await transport(
    url,
    {
      method: "POST",
      body: formData,
      signal: options.signal,
    },
    options.session,
  );

  if (!response.ok) {
    throw new Error(
      `No fue posible subir la fotografía "${foto.name}" (código ${response.status}).`,
    );
  }

  const photo: FotografiaFicha = await response.json();
  invalidateInspectionQueries(options.session);
  return photo;
}
