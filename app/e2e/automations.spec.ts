import { expect, test } from "@playwright/test";
import { ENGINE_TOKEN, ENGINE_URL } from "./env";

const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;

test("Yarbis propone una automatización, se activa y un webhook la dispara", async ({ page, request }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("automatiza ventas");
  await box.press("Enter");
  const card = page.getByTestId("automation-card");
  await expect(card).toContainText("Por activar");
  await card.getByRole("button", { name: "Activar" }).click();
  await expect(card).toContainText("Activa");
  const codes = page.getByTestId("automation-secret").locator("code");
  await expect(codes).toHaveCount(3); // allTextContents no espera
  const [url, secret] = await codes.allTextContents();

  // El puerto se abre en la siguiente vuelta del motor.
  await expect
    .poll(
      () =>
        request
          .post(url!, { headers: { Authorization: `Bearer ${secret}` }, data: { venta: 7 } })
          .then((r) => r.status())
          .catch(() => 0),
      { timeout: 20_000 },
    )
    .toBe(202);

  await page.getByRole("button", { name: "Ajustes" }).first().click();
  await page.getByRole("button", { name: "Automatizaciones" }).click();
  const row = page.getByTestId("automation-row");
  await row.getByText("Historial").click();
  await expect(row).toContainText("Hecho");
  await row.getByRole("button", { name: "Resultados" }).click();
  await expect(page.getByTestId("followup-marker")).toContainText("ventas");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco:");
});

test("crear una regla en Ajustes: errores claros, activar y borrar", async ({ page }) => {
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto(open);
  await page.getByRole("button", { name: "Ajustes" }).first().click();
  await page.getByRole("button", { name: "Automatizaciones" }).click();
  await page.getByRole("button", { name: "Nueva automatización" }).click();
  const form = page.getByRole("form", { name: "Nueva automatización" });
  await form.getByLabel("Nombre").fill("Facturas");
  await form.getByLabel("Cuándo").selectOption("folder");
  await form.getByLabel("Carpeta", { exact: true }).fill("/no/existe");
  await form.getByLabel("Instrucciones para Yarbis").fill("Dime el total");
  await form.getByRole("button", { name: "Crear" }).click();
  await expect(form).toContainText(/No existe la carpeta|ruta completa/);

  await form.getByLabel("Cuándo").selectOption("startup");
  await form.getByRole("button", { name: "Crear" }).click();
  const row = page.getByTestId("automation-row").filter({ hasText: "Facturas" });
  await expect(row).toContainText("Por activar");
  await row.getByRole("button", { name: "Activar" }).click();
  await expect(row).toContainText("Activa");
  await row.getByRole("button", { name: "Borrar Facturas" }).click();
  await expect(row).toHaveCount(0);
});
