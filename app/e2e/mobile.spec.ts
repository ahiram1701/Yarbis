import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { E2E_TMP, ENGINE_TOKEN, ENGINE_URL } from "./env";

// Se ejecuta en WebKit con perfil de iPhone (proyecto "mobile-webkit"): Safari dibuja
// distinto que Chromium y aqui han aparecido fallos que en escritorio no se veian.
const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;

test("iPhone: la barra lateral muestra el titulo de las conversaciones", async ({ page }) => {
  const name = `titulo visible en iphone ${Date.now()}`;
  await page.goto(open);
  await page.getByRole("button", { name: "Abrir menú" }).click();
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill(name);
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByTestId("assistant-message").last()).toContainText(`eco: ${name}`);

  await page.getByRole("button", { name: "Abrir menú" }).click();
  const nav = page.getByRole("navigation", { name: "Conversaciones" });
  const title = nav.getByText(name, { exact: true });
  await expect(title).toBeVisible();
  const rect = await title.boundingBox();
  expect(rect?.width ?? 0).toBeGreaterThan(40);
  expect(rect?.height ?? 0).toBeGreaterThan(8);
  // Y se lee: color de texto opaco y distinto del fondo de la barra.
  const ink = await title.evaluate((el) => {
    const style = getComputedStyle(el);
    const aside = getComputedStyle(el.closest("aside")!);
    return { color: style.color, fill: style.webkitTextFillColor, background: aside.backgroundColor, opacity: style.opacity };
  });
  expect(ink.color).not.toBe(ink.background);
  expect(ink.fill).not.toMatch(/rgba\(.*, 0\)$|transparent/);
  expect(ink.opacity).toBe("1");
  await page.screenshot({ path: test.info().outputPath("barra-lateral-iphone.png") });
  // Al abrir el cajon en tactil, la app manda al motor las medidas de la fila.
  const report = join(E2E_TMP, "home", "client-diagnostics.jsonl");
  await expect.poll(() => existsSync(report) && readFileSync(report, "utf-8").includes('"sidebar-row"')).toBe(true);

  // La cabecera del chat tambien muestra el titulo.
  await title.click();
  const heading = page.getByRole("heading", { name });
  expect((await heading.boundingBox())?.width ?? 0).toBeGreaterThan(40);
});

test("iPhone: fijar, vista previa del ultimo mensaje y ajustes en pantallas", async ({ page }) => {
  const name = `fijar ${Date.now()}`;
  await page.goto(open);
  await page.getByRole("button", { name: "Abrir menú" }).click();
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill(name);
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByTestId("assistant-message").last()).toContainText(`eco: ${name}`);

  await page.getByRole("button", { name: "Abrir menú" }).click();
  const nav = page.getByRole("navigation", { name: "Conversaciones" });
  const row = nav.getByTestId("conversation-row").filter({ hasText: name });
  await expect(row.getByTestId("conversation-preview")).toContainText(`eco: ${name}`);

  await row.getByRole("button", { name: `Más acciones para ${name}` }).click();
  await page.getByRole("menuitem", { name: "Fijar arriba" }).click();
  await expect(nav.getByRole("region", { name: "Fijadas" })).toContainText(name);

  // Ajustes en el movil: lista de secciones → pantalla de la seccion → atras.
  await page.getByRole("button", { name: /^Ajustes/ }).click();
  await page.getByRole("searchbox", { name: "Buscar en ajustes" }).fill("fondo");
  await page.getByRole("button", { name: "Apariencia" }).click();
  await expect(page.getByRole("radiogroup", { name: "Animaciones" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Secciones de ajustes" })).toBeHidden();
  await page.getByRole("button", { name: "Ajustes", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Secciones de ajustes" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("ajustes-iphone.png") });
});
