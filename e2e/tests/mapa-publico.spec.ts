import { expect, test } from "@playwright/test";

test.describe("Mapa público sin autenticación (PA-02, RF-2, TC-05)", () => {
  test("carga el mapa público de Concepción sin exigir sesión ni exponer fichas internas", async ({
    page,
  }) => {
    const isApiMode = process.env.NEXT_PUBLIC_API_MODE === "api";
    const apiResponsePromise = isApiMode
      ? page.waitForResponse(
          (res) =>
            res.url().includes("/api/v1/publico/riesgo") &&
            res.request().method() === "GET",
          { timeout: 30_000 },
        )
      : null;

    await page.goto("/mapa");

    await expect(page).toHaveURL(/\/mapa$/);
    await expect(
      page.getByRole("heading", { level: 1, name: /Mapa público de puntos críticos/i }),
    ).toBeVisible();
    await expect(page.getByText("Acceso público", { exact: true })).toBeVisible();
    await expect(
      page.getByText(/Consulta abierta, sin necesidad de cuenta/i),
    ).toBeVisible();

    if (apiResponsePromise) {
      const apiResponse = await apiResponsePromise;
      expect(apiResponse.status()).toBe(200);
      const geojson = (await apiResponse.json()) as {
        type?: string;
        features?: Array<{ properties?: Record<string, unknown> }>;
      };
      expect(geojson.type).toBe("FeatureCollection");
      expect(Array.isArray(geojson.features)).toBe(true);
      expect(geojson.features!.length).toBeGreaterThanOrEqual(2671);
      const sampleProps = geojson.features![0]?.properties ?? {};
      expect(sampleProps).not.toHaveProperty("fichas");
      expect(sampleProps).not.toHaveProperty("notas");
    }

    const listaPanel = page.locator("#lista-puntos-publicos");
    await expect(listaPanel).toBeVisible({ timeout: 20_000 });
    await expect(listaPanel.getByText(/\d+ de \d+ puntos visibles/)).toBeVisible();

    // No debe exponer acciones ni formularios internos de inspección municipal
    await expect(page.getByRole("button", { name: "Nueva inspección" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Editar ficha propia" })).toHaveCount(0);
  });
});
