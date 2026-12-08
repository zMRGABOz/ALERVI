import { expect, test } from "@playwright/test";

test.describe("Calibración de ponderaciones (RF-4, RB-5, RB-8)", () => {
  test.skip(
    process.env.NEXT_PUBLIC_API_MODE === "api",
    "Solo se ejecuta en modo mock sin backend real.",
  );

  test("valida suma 100 % y guarda nueva calibración como Administrador", async ({ page }) => {
    await page.goto("/resumen");

    // Cambiar perfil local a Administrador (solo Administrador accede a /ponderaciones)
    const selectorPerfil = page.getByLabel("Perfil de demostración");
    await expect(selectorPerfil).toBeVisible();
    await selectorPerfil.selectOption("administrador");

    await page.goto("/ponderaciones");
    await expect(page.getByRole("heading", { level: 1, name: "Ponderaciones" })).toBeVisible();

    const severidad = page.getByLabel("Severidad (%)");
    const frecuencia = page.getByLabel("Frecuencia (%)");
    const tendencia = page.getByLabel("Tendencia (%)");
    const contexto = page.getByLabel("Contexto (%)");
    const guardarBtn = page.getByRole("button", { name: "Guardar ponderaciones" });

    await expect(severidad).toBeEnabled();

    // 1. Suma distinta de 100 % debe ser rechazada en cliente (RB-5)
    await severidad.fill("50");
    await frecuencia.fill("25");
    await tendencia.fill("20");
    await contexto.fill("20");
    await guardarBtn.click();
    await expect(
      page.getByText("Ajusta los porcentajes para que sumen 100 %.", { exact: true }),
    ).toBeVisible();

    // 2. Suma exacta de 100 % guarda y confirma nueva versión
    await severidad.fill("40");
    await frecuencia.fill("20");
    await tendencia.fill("20");
    await contexto.fill("20");
    await page.getByLabel("Descripción del cambio (opcional)").fill("Calibración E2E RF-4");
    await guardarBtn.click();

    await expect(page.getByText(/Ponderaciones guardadas/i)).toBeVisible();
  });
});
