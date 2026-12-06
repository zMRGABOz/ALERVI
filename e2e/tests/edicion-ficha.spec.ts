import { expect, test } from "@playwright/test";

test.describe("Edición de ficha propia en terreno (RF-7, RB-11)", () => {
  test.skip(
    process.env.NEXT_PUBLIC_API_MODE === "api",
    "Solo se ejecuta en modo mock sin backend real.",
  );

  test("permite al inspector autor editar observaciones de su ficha recién creada", async ({
    page,
  }) => {
    const notaInicial = "Nota E2E inicial para edición de ficha.";
    const notaEditada = "Nota E2E actualizada tras verificación en terreno.";

    await page.goto("/ranking");
    const firstRow = page.getByRole("table").locator("tbody tr").first();
    await expect(firstRow).toBeVisible();
    const nombrePunto = await firstRow.getByRole("rowheader").innerText();
    await firstRow.getByRole("button", { name: `Acciones de ${nombrePunto}`, exact: true }).click();
    await page
      .getByRole("menuitem", { name: `Ver historial de fichas de ${nombrePunto}`, exact: true })
      .click();

    await expect(page).toHaveURL(/\/terreno\?.*punto=/);
    await page.getByRole("button", { name: "Nueva inspección", exact: true }).click();

    const formulario = page.getByRole("region", { name: "Registro de inspección", exact: true });
    await expect(
      formulario.getByRole("heading", { level: 2, name: /Ficha Técnica de Inspección/i }),
    ).toBeVisible();

    const factorBtn = formulario.locator("button[aria-pressed]").first();
    await factorBtn.click();
    await formulario
      .getByRole("textbox", { name: "Observaciones Técnicas y Diagnóstico de Campo", exact: true })
      .fill(notaInicial);

    await formulario
      .getByRole("button", { name: /Registrar Ficha de Inspección/i })
      .click();

    const ficha = page.getByTestId(/^ficha-item-\d+$/).filter({ hasText: notaInicial });
    await expect(ficha).toHaveCount(1);

    await ficha.getByRole("button", { name: /^Ficha #\d+/ }).click();
    await ficha.getByRole("button", { name: "Editar ficha propia", exact: true }).click();

    await expect(ficha.getByText(/^Editando Ficha #\d+$/)).toBeVisible();
    await ficha.locator("textarea").fill(notaEditada);
    await ficha.getByRole("button", { name: "Guardar cambios", exact: true }).click();

    await expect(page.getByTestId(/^ficha-item-\d+$/).filter({ hasText: notaEditada })).toHaveCount(
      1,
    );
  });
});
