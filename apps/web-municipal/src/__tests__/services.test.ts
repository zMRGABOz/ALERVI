import { ApiError, apiRequest } from "@/services/api";
import { login, LoginError } from "@/services/auth";
import { getInspectionFactors } from "@/services/factores";
import { createFicha, getInspectionSummary } from "@/services/inspections";
import { normalizePointDetail, scoringIssues } from "@/services/point-detail-response";
import { getWeights, updateWeights } from "@/services/ponderaciones";
import { getPointDetail } from "@/services/puntos";
import {
  getCachedQuery,
  invalidateInspectionQueries,
  invalidateQueryGroup,
  queryKey,
  registerQuerySession,
} from "@/services/query-cache";
import { getRanking } from "@/services/ranking";
import { assertRankingResponse } from "@/services/ranking-response";
import { getRiskPoints } from "@/services/riesgo";
import { invalidateSession, subscribeSessionInvalidation } from "@/services/session-invalidation";
import { TransportSessionError } from "@/services/transport";
import type { RealSession } from "@/types/session";

jest.mock("@/config/env", () => ({
  env: {
    apiMode: "mock",
    apiBaseUrl: "http://localhost:8000/",
    cartoBasemapKey: null,
  },
}));

const mockTransport = jest.fn();

jest.mock("@/services/transport", () => {
  const actual = jest.requireActual("@/services/transport");
  return {
    ...actual,
    transport: (...args: unknown[]) => mockTransport(...args),
  };
});

import { env } from "@/config/env";
const mutableEnv = env as { apiMode: "mock" | "api-stub" | "api" };

function makeRealSession(overrides: Partial<RealSession> = {}): RealSession {
  const controller = new AbortController();
  return {
    source: "real",
    accessToken: "jwt-token-valido",
    expiresAt: Date.now() + 60_000,
    rol: "inspector",
    revision: 1,
    signal: controller.signal,
    usuario: {
      id_usuario: 1,
      correo: "inspector@alervi.test",
      rol: "inspector",
      activo: true,
      fecha_creacion: "2026-01-01T00:00:00Z",
    },
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

beforeEach(() => {
  mutableEnv.apiMode = "mock";
  mockTransport.mockReset();
});

describe("services/session-invalidation", () => {
  it("suscribe, notifica y desuscribe listeners", () => {
    const fn = jest.fn();
    const unsub = subscribeSessionInvalidation(fn);
    const session = makeRealSession();
    invalidateSession(session);
    expect(fn).toHaveBeenCalledWith(session);
    unsub();
    invalidateSession(session);
    expect(fn).toHaveBeenCalledTimes(1);
  });
});

describe("services/ranking-response", () => {
  const validPoint = {
    id_punto: 101,
    posicion_ranking: 1,
    nombre_interseccion: "O'Higgins / Aníbal Pinto",
    comuna: "Concepción",
    latitud: -36.827,
    longitud: -73.05,
    nivel_riesgo: "CRITICO",
    indice_prioridad: 82.5,
    severidad_s: 80,
    frecuencia_f: 70,
    tendencia_t: 65,
    contexto_c: 90,
    total_siniestros: 15,
    total_fallecidos: 1,
    total_graves: 4,
    estado_indice: "CALCULADO",
  };
  const validRanking = {
    total_puntos: 1,
    comuna: "Concepción",
    periodo: "2020-2025",
    configuracion_version: "v1.0-oficial-2026",
    fecha_calculo: "2026-11-15T12:00:00Z",
    puntos: [validPoint],
    puntos_sin_indice: [
      {
        id_punto: 102,
        nombre_interseccion: "Sin datos",
        comuna: "Concepción",
        latitud: -36.82,
        longitud: -73.04,
        motivo: "Sin registros",
        estado_indice: "SIN_INDICE_DISPONIBLE",
      },
    ],
  };

  it("acepta un ranking válido y rechaza respuestas o períodos inválidos", () => {
    expect(() =>
      assertRankingResponse(validRanking, {
        comuna: "Concepción",
        periodo_inicio: 2020,
        periodo_fin: 2025,
        limit: 10,
      }),
    ).not.toThrow();
    expect(() => assertRankingResponse(null, {})).toThrow(ApiError);
    expect(() =>
      assertRankingResponse(validRanking, { comuna: "Concepción", anio: 2024 }),
    ).toThrow(/no coincide con los filtros/);
    expect(() =>
      assertRankingResponse(
        { ...validRanking, puntos: [{ ...validPoint, estado_indice: "OTRO" }] },
        {},
      ),
    ).toThrow(ApiError);
    expect(() =>
      assertRankingResponse({ ...validRanking, puntos: [validPoint, validPoint] }, {}),
    ).toThrow(ApiError);
    expect(() =>
      assertRankingResponse(
        {
          ...validRanking,
          puntos_sin_indice: [{ ...validRanking.puntos_sin_indice[0], estado_indice: "MAL" }],
        },
        {},
      ),
    ).toThrow(ApiError);
  });
});

describe("services/point-detail-response", () => {
  const fullDetail = {
    id_punto: 101,
    nombre_interseccion: "Cruce Central",
    comuna: "Concepción",
    latitud: -36.827,
    longitud: -73.05,
    nivel_riesgo: "CRITICO",
    indice_prioridad: 75,
    estado_indice: "CALCULADO",
    configuracion_pesos_version: "v1.0",
    desglose_scoring: {
      formula: "IP = 0.35*S + 0.25*F + 0.20*T + 0.20*C",
      w_severidad: 0.35,
      severidad_s: 100,
      aporte_severidad: 35,
      w_frecuencia: 0.25,
      frecuencia_f: 80,
      aporte_frecuencia: 20,
      w_tendencia: 0.2,
      tendencia_t: 50,
      aporte_tendencia: 10,
      w_contexto: 0.2,
      contexto_c: 50,
      aporte_contexto: 10,
    },
    historico_anual: [
      { anio: 2025, cantidad_siniestros: 5, fallecidos: 1, graves: 2, menos_graves: 1, leves: 1 },
      { anio: 2024, cantidad_siniestros: 3, fallecidos: 0, graves: 1, menos_graves: 1, leves: 1 },
    ],
    entorno_urbano: {
      buffer_metros: 150,
      total_colegios_buffer: 1,
      total_paraderos_buffer: 2,
      colegio_mas_cercano: { id_elemento: 10, categoria: "colegio", nombre: "Liceo", distancia_m: 80 },
      paradero_mas_cercano: null,
    },
    total_fichas_inspeccion: 2,
    explicacion_tecnica: "Detalle",
    advertencia_legal: "Prioridad relativa",
  };

  it("normaliza detalle completo, detalle parcial y detecta inconsistencias de scoring", () => {
    const normalized = normalizePointDetail(fullDetail, 101);
    expect(normalized.partial).toBe(false);
    expect(normalized.historico_anual?.map((r) => r.anio)).toEqual([2024, 2025]);
    expect(scoringIssues(normalized)).toEqual([]);

    expect(() => normalizePointDetail({ id_punto: 999 }, 101)).toThrow(ApiError);

    const partial = normalizePointDetail(
      {
        id_punto: 101,
        nombre_interseccion: "Cruce Central",
        comuna: "Concepción",
        desglose_scoring: "invalido",
        historico_anual: [{ anio: 2024 }, { anio: 2024 }],
        entorno_urbano: {
          buffer_metros: 150,
          total_colegios_buffer: 0,
          total_paraderos_buffer: 0,
          colegio_mas_cercano: { categoria: "paradero" },
          paradero_mas_cercano: undefined,
        },
      },
      101,
    );
    expect(partial.partial).toBe(true);
    expect(partial.desglose_scoring).toBeNull();
    expect(partial.historico_anual).toBeNull();
    expect(scoringIssues(partial)).toEqual([]);

    const badScoring = normalizePointDetail(
      {
        ...fullDetail,
        indice_prioridad: 99,
        desglose_scoring: {
          ...fullDetail.desglose_scoring,
          w_severidad: 0.5,
          aporte_severidad: 10,
        },
      },
      101,
    );
    expect(scoringIssues(badScoring)).toHaveLength(3);
  });
});

describe("services/api y endpoints de servicios", () => {
  it("apiRequest maneja errores HTTP, validationIssues, timeout, cancelación y JSON inválido", async () => {
    await expect(
      apiRequest("/api/v1/ranking", { auth: "required", session: undefined as never }),
    ).rejects.toMatchObject({ status: 401, code: "SESION_REQUERIDA" });

    const cyclic: Record<string, unknown> = {};
    cyclic.self = cyclic;
    await expect(apiRequest("/api/v1/ranking", { body: cyclic })).rejects.toMatchObject({
      code: "SOLICITUD_INVALIDA",
    });
    await expect(apiRequest("/api/v1/ranking", { timeoutMs: 0 })).rejects.toMatchObject({
      code: "SOLICITUD_INVALIDA",
    });

    mockTransport.mockResolvedValueOnce(
      jsonResponse(
        { codigo: "VALIDACION", detail: [{ loc: ["body", "anio"], msg: "inválido" }] },
        422,
      ),
    );
    await expect(
      apiRequest("/api/v1/ranking", { query: { anio: 2024, nulo: null } }),
    ).rejects.toMatchObject({
      status: 422,
      code: "VALIDACION",
      validationIssues: [{ path: ["body", "anio"], message: "inválido" }],
    });

    for (const [status, body] of [
      [401, { detail: "No autorizado" }],
      [403, {}],
      [404, { mensaje: "No encontrado" }],
      [423, {}],
      [500, {}],
      [418, {}],
    ] as const) {
      mockTransport.mockResolvedValueOnce(jsonResponse(body, status));
      await expect(apiRequest("/api/v1/ranking")).rejects.toMatchObject({ status });
    }

    mockTransport.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError("bad json");
      },
    } as unknown as Response);
    await expect(apiRequest("/api/v1/ranking")).rejects.toMatchObject({
      code: "RESPUESTA_INVALIDA",
    });

    mockTransport.mockRejectedValueOnce(new TransportSessionError("Expirada", "SESION_EXPIRADA"));
    await expect(apiRequest("/api/v1/ranking")).rejects.toMatchObject({
      status: 401,
      code: "SESION_EXPIRADA",
    });

    mockTransport.mockRejectedValueOnce(new Error("ECONNREFUSED"));
    await expect(apiRequest("/api/v1/ranking")).rejects.toMatchObject({
      status: 0,
      code: "ERROR_RED",
    });

    const ac = new AbortController();
    ac.abort();
    mockTransport.mockRejectedValueOnce(new DOMException("Aborted", "AbortError"));
    await expect(apiRequest("/api/v1/ranking", { signal: ac.signal })).rejects.toMatchObject({
      code: "SOLICITUD_CANCELADA",
    });
  });

  it("cubre factores, ponderaciones, puntos, ranking, riesgo, summary y query-cache", async () => {
    const session = makeRealSession();
    registerQuerySession(session);

    mockTransport.mockResolvedValueOnce(
      jsonResponse([
        { id_factor: 1, nombre: "Falta de señalización", activo: true, descripcion: "desc" },
        { id_factor: 2, nombre: "Inactivo", activo: false },
      ]),
    );
    const factores = await getInspectionFactors({ session });
    expect(factores).toHaveLength(1);

    const sessionBadFactors = makeRealSession();
    mockTransport.mockResolvedValueOnce(jsonResponse("no-array"));
    await expect(getInspectionFactors({ session: sessionBadFactors })).rejects.toMatchObject({
      code: "RESPUESTA_INVALIDA",
    });

    const weights = {
      w_severidad: 0.35,
      w_frecuencia: 0.25,
      w_tendencia: 0.2,
      w_contexto: 0.2,
      suma_pesos: 1,
      version: "v1.0",
      fecha_calibracion: "2026-11-01T00:00:00Z",
    };
    mockTransport.mockResolvedValueOnce(jsonResponse(weights));
    expect(await getWeights({ session })).toEqual(weights);
    mockTransport.mockResolvedValueOnce(jsonResponse(weights));
    expect(
      await updateWeights(
        { w_severidad: 0.35, w_frecuencia: 0.25, w_tendencia: 0.2, w_contexto: 0.2 },
        { session },
      ),
    ).toEqual(weights);

    await expect(getPointDetail(0, { session })).rejects.toMatchObject({
      code: "PUNTO_ID_INVALIDO",
    });
    mockTransport.mockResolvedValueOnce(
      jsonResponse({
        id_punto: 101,
        nombre_interseccion: "Cruce 101",
        comuna: "Concepción",
      }),
    );
    expect((await getPointDetail(101, { session })).id_punto).toBe(101);

    mockTransport.mockResolvedValueOnce(
      jsonResponse({
        total_puntos: 0,
        comuna: "Concepción",
        periodo: "2020-2025",
        configuracion_version: "v1.0",
        fecha_calculo: "2026-11-15T12:00:00Z",
        puntos: [],
        puntos_sin_indice: [],
      }),
    );
    expect((await getRanking({ comuna: "Concepción", limit: 10, offset: 0 }, { session })).total_puntos).toBe(0);

    mockTransport.mockResolvedValueOnce(jsonResponse({ type: "FeatureCollection", features: [] }));
    expect((await getRiskPoints({ comuna: "Concepción" })).features).toEqual([]);

    mockTransport.mockResolvedValueOnce(
      jsonResponse({
        total_fichas_inspeccion: 5,
        puntos: [
          { id_punto: 20, total_fichas_inspeccion: 2 },
          { id_punto: 10, total_fichas_inspeccion: 3 },
        ],
      }),
    );
    const summary = await getInspectionSummary({ session });
    expect(summary.puntos.map((p) => p.id_punto)).toEqual([10, 20]);

    const sessionBadSummary = makeRealSession();
    mockTransport.mockResolvedValueOnce(jsonResponse({ total_fichas_inspeccion: 99, puntos: [] }));
    await expect(getInspectionSummary({ session: sessionBadSummary })).rejects.toMatchObject({
      code: "RESUMEN_INSPECCIONES_INVALIDO",
    });

    mockTransport.mockResolvedValueOnce(jsonResponse({ id_ficha: 1, id_punto: 999 }, 201));
    await expect(
      createFicha(
        { id_punto: 101, fecha_visita: "2026-11-10", factores_riesgo_ids: [1], notas: "ok" },
        { session },
      ),
    ).rejects.toMatchObject({ code: "FICHA_RESPUESTA_INVALIDA" });

    invalidateInspectionQueries(session, 101);
    invalidateInspectionQueries(session);
    invalidateQueryGroup("ranking", session);

    const expiredSession = makeRealSession({ expiresAt: Date.now() - 1000 });
    registerQuerySession(expiredSession);
    const q = getCachedQuery<string>(queryKey("test-expired"), expiredSession);
    await expect(q.load(async () => "ok")).rejects.toMatchObject({ code: "SESION_EXPIRADA" });
  });
});

describe("services/auth", () => {
  it("rechaza en mock y clasifica respuestas exitosas y errores en modo api", async () => {
    await expect(login({ correo: "a@b.cl", password: "123" })).rejects.toMatchObject({
      kind: "unavailable",
      code: "LOGIN_NO_DISPONIBLE_EN_MOCK",
    });

    mutableEnv.apiMode = "api";

    mockTransport.mockResolvedValueOnce(
      jsonResponse({
        access_token: "token-real-123",
        token_type: "bearer",
        expires_in: 28800,
        mfa_requerido: false,
        usuario: {
          id_usuario: 7,
          correo: "inspector@alervi.test",
          rol: "inspector",
          activo: true,
          fecha_creacion: "2026-01-01T00:00:00Z",
        },
      }),
    );
    const ok = await login({ correo: "inspector@alervi.test", password: "secret" });
    expect(ok.accessToken).toBe("token-real-123");

    mockTransport.mockResolvedValueOnce(jsonResponse({ mfa_requerido: true }));
    await expect(login({ correo: "admin@alervi.test", password: "secret" })).rejects.toMatchObject({
      kind: "mfa-required",
    });

    mockTransport.mockResolvedValueOnce(jsonResponse({ access_token: "alervi-demo:bad" }));
    await expect(login({ correo: "a@b.cl", password: "123" })).rejects.toMatchObject({
      kind: "invalid-response",
    });

    const errorCases: Array<[number, unknown, LoginError["kind"]]> = [
      [401, { codigo: "MFA_REQUERIDO", detail: "segundo factor requerido" }, "mfa-required"],
      [401, { codigo: "MFA_INVALIDO", detail: "código MFA incorrecto" }, "mfa-invalid"],
      [403, { detail: "Cuenta bloqueada" }, "locked"],
      [401, { detail: "Credenciales inválidas" }, "credentials"],
      [422, { detail: [{ loc: ["body", "codigo_mfa"], msg: "6 dígitos" }] }, "mfa-invalid"],
      [400, { detail: "Payload inválido" }, "validation"],
      [503, { detail: "Sin BD" }, "unavailable"],
    ];
    for (const [status, body, expectedKind] of errorCases) {
      mockTransport.mockResolvedValueOnce(jsonResponse(body, status));
      await expect(login({ correo: "a@b.cl", password: "123" })).rejects.toMatchObject({
        kind: expectedKind,
      });
    }
  });
});
