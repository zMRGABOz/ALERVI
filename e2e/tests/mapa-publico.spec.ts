import { expect, test } from "@playwright/test";

test.describe("Mapa público sin autenticación (PA-02, RF-2, TC-05)", () => {
  test("carga el mapa público de Concepción sin exigir sesión ni exponer fichas internas", async ({
    page,
  }) => {
    await page.goto("/mapa");

    await expect(page).toHaveURL(/\/mapa$/);
    await expect(
      page.getByRole("heading", { level: 1, name: /Mapa público de puntos críticos/i }),
    ).toBeVisible();
    await expect(page.getByText("Acceso público", { exact: true })).toBeVisible();
    await expect(
      page.getByText(/Consulta abierta, sin necesidad de cuenta/i),
    ).toBeVisible();

    // No debe exponer acciones ni formularios internos de inspección municipal
    await expect(page.getByRole("button", { name: "Nueva inspección" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Editar ficha propia" })).toHaveCount(0);
  });
});
