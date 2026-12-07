import { rankingDataCoverage, rankingYearOptions } from "@/config/data-coverage";
import { canUseDemoSession, DEMO_PROFILE_STORAGE_KEY } from "@/config/demo-session";
import { parsePublicEnv } from "@/config/env";
import { publicMapConfig, withCartoBasemapKey } from "@/config/map";
import { getMunicipalNavigation, municipalEntry, publicNavigation } from "@/config/navigation";
import {
  defaultPointDisplayFields,
  describePointDisplayFilter,
  filterDisplayedPoints,
  validatePointDisplayFields,
} from "@/config/point-display-filters";
import { initialRankingQuery } from "@/config/ranking";
import {
  defaultRankingFilterFields,
  parseRankingSearch,
  rankingFilterKey,
  rankingFilterSearch,
  validateRankingFilterFields,
} from "@/config/ranking-filters";
import { isRiskLevel, riskLevels, unscoredRisk } from "@/config/risk-levels";
import {
  inspectionHref,
  loginHref,
  parseInspectionNavigationContext,
  parsePointId,
  parsePointNavigationContext,
  pointDetailHref,
  publicMapHref,
  routes,
  safeLoginReturnTo,
  safeRankingReturnTo,
} from "@/config/routes";

describe("config/env y data-coverage", () => {
  it("parsePublicEnv valida modo, URL, credenciales y clave Carto", () => {
    const def = parsePublicEnv({});
    expect(def.apiMode).toBe("mock");
    expect(def.apiBaseUrl).toBe("http://localhost:8000/");
    expect(def.cartoBasemapKey).toBeNull();

    const api = parsePublicEnv({
      NEXT_PUBLIC_API_MODE: "api",
      NEXT_PUBLIC_API_BASE_URL: "https://api.alervi.cl",
      NEXT_PUBLIC_CARTO_BASEMAP_KEY: "  clave123  ",
    });
    expect(api.apiMode).toBe("api");
    expect(api.apiBaseUrl).toBe("https://api.alervi.cl/");
    expect(api.cartoBasemapKey).toBe("clave123");

    expect(() => parsePublicEnv({ NEXT_PUBLIC_API_MODE: "invalid" })).toThrow();
    expect(() => parsePublicEnv({ NEXT_PUBLIC_API_BASE_URL: "no-es-url" })).toThrow();
    expect(() => parsePublicEnv({ NEXT_PUBLIC_API_BASE_URL: "ftp://api.alervi.cl" })).toThrow();
    expect(() =>
      parsePublicEnv({ NEXT_PUBLIC_API_BASE_URL: "https://user:pass@api.alervi.cl" }),
    ).toThrow();
    expect(() =>
      parsePublicEnv({ NEXT_PUBLIC_CARTO_BASEMAP_KEY: "clave con espacios" }),
    ).toThrow();
  });

  it("rankingDataCoverage y rankingYearOptions exponen rango 2020-2025", () => {
    expect(rankingDataCoverage.startYear).toBe(2020);
    expect(rankingDataCoverage.endYear).toBe(2025);
    expect(rankingYearOptions).toEqual([2025, 2024, 2023, 2022, 2021, 2020]);
  });
});

describe("config/demo-session", () => {
  it("habilita demo solo en development + mock + loopback", () => {
    expect(DEMO_PROFILE_STORAGE_KEY).toBe("alervi.demo-profile");
    expect(canUseDemoSession()).toBe(false);
    expect(
      canUseDemoSession({ nodeEnv: "production", apiMode: "mock", hostname: "localhost" }),
    ).toBe(false);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "api", hostname: "localhost" }),
    ).toBe(false);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: null }),
    ).toBe(false);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "localhost" }),
    ).toBe(true);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "127.0.0.1" }),
    ).toBe(true);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "example.com" }),
    ).toBe(false);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "[::1]" }),
    ).toBe(true);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "::1" }),
    ).toBe(true);
    expect(
      canUseDemoSession({ nodeEnv: "development", apiMode: "mock", hostname: "invalid:host:!!!" }),
    ).toBe(false);
  });
});

describe("config/map, risk-levels, navigation y ranking", () => {
  it("withCartoBasemapKey agrega clave solo a hosts Carto por HTTPS", () => {
    expect(withCartoBasemapKey("https://basemaps.cartocdn.com/style.json", null)).toBe(
      "https://basemaps.cartocdn.com/style.json",
    );
    expect(withCartoBasemapKey("no-url", "abc")).toBe("no-url");
    expect(withCartoBasemapKey("http://basemaps.cartocdn.com/style.json", "abc")).toBe(
      "http://basemaps.cartocdn.com/style.json",
    );
    expect(withCartoBasemapKey("https://otro.com/style.json", "abc")).toBe(
      "https://otro.com/style.json",
    );
    expect(withCartoBasemapKey("https://basemaps.cartocdn.com/style.json", "abc")).toBe(
      "https://basemaps.cartocdn.com/style.json?key=abc",
    );
    expect(publicMapConfig.comuna).toBe("Concepción");
  });

  it("riskLevels e isRiskLevel validan niveles de riesgo", () => {
    expect(isRiskLevel("CRITICO")).toBe(true);
    expect(isRiskLevel("ALTO")).toBe(true);
    expect(isRiskLevel("MEDIO")).toBe(true);
    expect(isRiskLevel("BAJO")).toBe(true);
    expect(isRiskLevel("OTRO")).toBe(false);
    expect(riskLevels.CRITICO.label).toBe("Crítico");
    expect(unscoredRisk.label).toBe("Sin índice");
  });

  it("getMunicipalNavigation filtra grupos segun rol", () => {
    expect(getMunicipalNavigation(null)).toEqual([]);
    const inspector = getMunicipalNavigation("inspector");
    expect(inspector.map((g) => g.id)).toEqual(["consulta", "inspecciones"]);
    const admin = getMunicipalNavigation("administrador");
    expect(admin.map((g) => g.id)).toEqual(["consulta", "inspecciones", "configuracion"]);
    expect(municipalEntry.href).toContain("/login");
    expect(publicNavigation[0].href).toBe("/mapa");
    expect(initialRankingQuery.limit).toBe(10);
  });
});

describe("config/point-display-filters", () => {
  it("valida campos, filtra y describe filtros de visualización", () => {
    expect(defaultPointDisplayFields()).toEqual({
      quantity: "",
      criterion: "criticidad",
      order: "desc",
    });

    expect(
      validatePointDisplayFields({ quantity: "5", criterion: "criticidad", order: "desc" }, true, null)
        .errors.quantity,
    ).toContain("Espera");
    expect(
      validatePointDisplayFields({ quantity: "5", criterion: "criticidad", order: "desc" }, true, 0)
        .errors.quantity,
    ).toContain("No hay puntos");
    expect(
      validatePointDisplayFields({ quantity: "99", criterion: "fichas", order: "bad" }, false, 10)
        .errors,
    ).toMatchObject({
      quantity: expect.any(String),
      criterion: expect.any(String),
      order: expect.any(String),
    });

    const valid = validatePointDisplayFields(
      { quantity: "2", criterion: "fichas", order: "asc" },
      true,
      10,
    );
    expect(valid.value).toEqual({ quantity: 2, criterion: "fichas", order: "asc" });

    const points = [
      { id_punto: 2, indice_prioridad: 50 },
      { id_punto: 1, indice_prioridad: 50 },
      { id_punto: 3, indice_prioridad: 90 },
    ];
    expect(filterDisplayedPoints(points, null)).toBe(points);
    expect(filterDisplayedPoints(points, valid.value, null)).toEqual([]);
    expect(
      filterDisplayedPoints(points, { quantity: 2, criterion: "criticidad", order: "desc" }).map(
        (p) => p.id_punto,
      ),
    ).toEqual([3, 1]);
    expect(
      filterDisplayedPoints(
        points,
        { quantity: 2, criterion: "fichas", order: "asc" },
        new Map([[3, 5], [1, 1]]),
      ).map((p) => p.id_punto),
    ).toEqual([2, 1]);

    expect(describePointDisplayFilter(null)).toBe("Sin filtro aplicado.");
    expect(
      describePointDisplayFilter({ quantity: 1, criterion: "criticidad", order: "asc" }),
    ).toContain("1 punto");
    expect(
      describePointDisplayFilter({ quantity: 3, criterion: "fichas", order: "desc" }),
    ).toContain("3 puntos");
  });
});

describe("config/ranking-filters", () => {
  it("valida modo anio/rango, parsea URLSearchParams y serializa búsqueda", () => {
    const def = defaultRankingFilterFields();
    expect(def.mode).toBe("rango");

    expect(validateRankingFilterFields({ ...def, mode: "anio", year: "2024" }).value).toEqual({
      mode: "anio",
      year: 2024,
      limit: 10,
    });
    expect(validateRankingFilterFields({ ...def, mode: "otro" }).errors.mode).toBeDefined();
    expect(validateRankingFilterFields({ ...def, limit: "999" }).errors.limit).toBeDefined();
    expect(validateRankingFilterFields({ ...def, startYear: "abc" }).errors.startYear).toBeDefined();
    expect(
      validateRankingFilterFields(
        { ...def, startYear: "2010" },
        { status: "confirmada", startYear: 2020, endYear: 2025, description: "" },
      ).errors.startYear,
    ).toContain("sintética");
    expect(
      validateRankingFilterFields(
        { ...def, startYear: "2030" },
        { status: "propuesta", startYear: 2020, endYear: 2025, description: "" },
      ).errors.startYear,
    ).toContain("pendiente");
    expect(
      validateRankingFilterFields({ ...def, startYear: "2025", endYear: "2020" }).errors.endYear,
    ).toBeDefined();

    const parsedValid = parseRankingSearch(new URLSearchParams("anio=2024&limit=20&comuna=Concepción"));
    expect(parsedValid.query).toEqual({ comuna: "Concepción", limit: 20, offset: 0, anio: 2024 });

    const parsedRange = parseRankingSearch(
      new URLSearchParams("periodo_inicio=2021&periodo_fin=2024&offset=10"),
    );
    expect(parsedRange.query).toEqual({
      comuna: "Concepción",
      limit: 10,
      offset: 10,
      periodo_inicio: 2021,
      periodo_fin: 2024,
    });

    const parsedErrors = parseRankingSearch(
      new URLSearchParams("anio=2024&anio=2025&periodo_inicio=2021&comuna=Santiago&offset=-1"),
    );
    expect(parsedErrors.query).toBeNull();
    expect(parsedErrors.errors.length).toBeGreaterThanOrEqual(3);

    expect(rankingFilterKey(new URLSearchParams("anio=2024&extra=1"))).toBe("anio=2024");
    expect(
      rankingFilterSearch(new URLSearchParams("extra=1&anio=2022"), {
        mode: "anio",
        year: 2025,
        limit: 20,
      }),
    ).toBe("extra=1&anio=2025&limit=20&offset=0");
    expect(
      rankingFilterSearch(new URLSearchParams("anio=2022"), {
        mode: "rango",
        startYear: 2020,
        endYear: 2024,
        limit: 50,
      }),
    ).toBe("periodo_inicio=2020&periodo_fin=2024&limit=50&offset=0");
    expect(rankingFilterSearch(new URLSearchParams("extra=1&anio=2022"), null)).toBe("extra=1");
  });
});

describe("config/routes", () => {
  it("parsea IDs y construye/sanitiza rutas de mapa, detalle, terreno y login", () => {
    expect(parsePointId("101")).toBe(101);
    expect(parsePointId("0")).toBeNull();
    expect(parsePointId("abc")).toBeNull();

    expect(safeRankingReturnTo(undefined)).toBe(routes.ranking);
    expect(safeRankingReturnTo("//evil.com")).toBe(routes.ranking);
    expect(safeRankingReturnTo("/ranking?anio=2024")).toBe("/ranking?anio=2024");
    expect(safeRankingReturnTo("/ranking?anio=1990")).toBe(routes.ranking);
    expect(safeRankingReturnTo("/ranking?%E0%A4%A")).toBe(routes.ranking);
    expect(safeRankingReturnTo("/otro")).toBe(routes.ranking);

    expect(publicMapHref(101, "/ranking?anio=2024")).toContain("/mapa?punto=101");
    expect(() => publicMapHref(0, "/ranking")).toThrow(RangeError);

    const detail = pointDetailHref(101, {
      returnTo: "/resumen",
      rankingPeriod: "2020-2025",
      rankingVersion: "v1.0",
    });
    expect(detail).toContain("/puntos/101?");
    expect(() => pointDetailHref(-1)).toThrow(RangeError);

    expect(
      parsePointNavigationContext({
        volver: "/ranking?anio=2024",
        periodo_origen: "2024",
        version_origen: "v1.1",
      }),
    ).toEqual({ returnTo: "/ranking?anio=2024", rankingPeriod: "2024", rankingVersion: "v1.1" });
    expect(parsePointNavigationContext({ volver: "/%E0%A4%A" }).returnTo).toBe(routes.ranking);
    expect(parsePointNavigationContext({ volver: "/otro" }).returnTo).toBe(routes.ranking);

    const insp = inspectionHref(101, "nueva", "/puntos/101?volver=%2Fresumen");
    expect(insp).toContain("/terreno?punto=101&vista=nueva");
    expect(inspectionHref(null, "historial")).toBe("/terreno?vista=historial");
    expect(() => inspectionHref(0, "nueva")).toThrow(RangeError);

    expect(parseInspectionNavigationContext({ punto: "101", vista: "nueva", volver: "/resumen" })).toEqual({
      id: 101,
      view: "nueva",
      returnTo: "/resumen",
      hasOrigin: true,
      invalid: false,
    });
    expect(parseInspectionNavigationContext({ punto: "bad", vista: "otra", volver: "/%E0%A4%A" }).invalid).toBe(
      true,
    );

    expect(safeLoginReturnTo(undefined)).toBe(routes.summary);
    expect(safeLoginReturnTo("/resumen")).toBe("/resumen");
    expect(safeLoginReturnTo("/ranking?anio=2024")).toBe("/ranking?anio=2024");
    expect(safeLoginReturnTo("/puntos/101?volver=%2Fresumen")).toContain("/puntos/101?");
    expect(safeLoginReturnTo("/terreno?punto=101&vista=nueva&volver=%2Fresumen")).toContain(
      "/terreno?punto=101",
    );
    expect(safeLoginReturnTo("/terreno?punto=1&punto=2")).toBe(routes.summary);
    expect(safeLoginReturnTo("/terreno?vista=mala")).toBe(routes.summary);
    expect(safeLoginReturnTo("/desconocida")).toBe(routes.summary);
    expect(safeLoginReturnTo("/%E0%A4%A")).toBe(routes.summary);
    expect(loginHref("/ranking")).toContain("/login?returnTo=");
  });
});
