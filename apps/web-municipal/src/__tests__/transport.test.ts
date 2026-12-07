import { subscribeSessionInvalidation } from "@/services/session-invalidation";
import type { DemoSession, RealSession } from "@/types/session";

const mockEnv = {
  apiMode: "mock" as "mock" | "api-stub" | "api",
  apiBaseUrl: "http://localhost:8000/",
  cartoBasemapKey: null as string | null,
};

jest.mock("@/config/env", () => ({
  get env() {
    return mockEnv;
  },
}));

import { transport } from "@/services/transport";

function makeRealSession(overrides: Partial<RealSession> = {}): RealSession {
  return {
    source: "real",
    accessToken: "jwt-token-valido",
    expiresAt: Date.now() + 60_000,
    rol: "inspector",
    revision: 1,
    signal: new AbortController().signal,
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

function makeDemoSession(): DemoSession {
  return {
    source: "demo",
    accessToken: null,
    rol: "inspector",
    revision: 1,
    signal: new AbortController().signal,
    usuario: {
      id_usuario: 1,
      correo: "demo@alervi.test",
      rol: "inspector",
      activo: true,
      fecha_creacion: "2026-01-01T00:00:00Z",
    },
  };
}

describe("services/transport", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    mockEnv.apiMode = "mock";
  });

  afterEach(() => {
    global.fetch = originalFetch;
    jest.restoreAllMocks();
  });

  it("rechaza tokens demo y sesiones inválidas en mock", async () => {
    await expect(
      transport(new URL("http://localhost:8000/api/v1/ranking"), {
        headers: { Authorization: "Bearer alervi-demo:abc" },
      }),
    ).rejects.toMatchObject({ code: "TOKEN_DEMO_NO_PERMITIDO" });

    await expect(
      transport(new URL("http://localhost:8000/api/v1/ranking"), {}, makeRealSession()),
    ).rejects.toMatchObject({ code: "SESION_DEMO_NO_DISPONIBLE" });
  });

  it("en modo api valida sesiones reales, rechaza demo/expiradas e invalida en 401", async () => {
    mockEnv.apiMode = "api";

    await expect(
      transport(new URL("http://localhost:8000/api/v1/ranking"), {}, makeDemoSession()),
    ).rejects.toMatchObject({ code: "SESION_DEMO_NO_PERMITIDA" });

    await expect(
      transport(
        new URL("http://localhost:8000/api/v1/ranking"),
        { headers: { Authorization: "Bearer distinto" } },
        makeRealSession(),
      ),
    ).rejects.toMatchObject({ code: "SESION_REQUERIDA" });

    const expired = makeRealSession({ expiresAt: Date.now() - 10 });
    await expect(
      transport(new URL("http://localhost:8000/api/v1/ranking"), {}, expired),
    ).rejects.toMatchObject({ code: "SESION_EXPIRADA" });

    const invalidated = jest.fn();
    const unsub = subscribeSessionInvalidation(invalidated);
    const active = makeRealSession();
    global.fetch = jest.fn().mockResolvedValue({ ok: false, status: 401 } as Response);

    const res = await transport(new URL("http://localhost:8000/api/v1/ranking"), {}, active);
    expect(res.status).toBe(401);
    expect(invalidated).toHaveBeenCalledWith(active);
    unsub();
  });
});
