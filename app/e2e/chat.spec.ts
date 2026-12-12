import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { E2E_TMP, ENGINE_TOKEN, ENGINE_URL } from "./env";

const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;

test("chat con streaming, permiso aprobado y reanudacion", async ({ page }) => {
  await page.goto(open);
  await expect(page).not.toHaveURL(/token=/); // el token no se queda en la barra
  await page.getByRole("button", { name: "Crear conversacion" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversacion" })).toBeVisible();

  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("hola e2e");
  await box.press("Enter");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola e2e");
  await expect(page.getByRole("navigation", { name: "Conversaciones" })).toContainText("hola e2e");

  await box.fill("escribe contenido e2e");
  await box.press("Enter");
  const card = page.getByTestId("permission-card");
  await expect(card).toContainText("write_file");

  // Recargar con el permiso pendiente: la ejecucion se reanuda sin duplicar tarjetas.
  await page.reload();
  await expect(page.getByTestId("permission-card")).toBeVisible();
  await expect(page.getByTestId("tool-card")).toHaveCount(1);

  await page.getByRole("button", { name: "Permitir", exact: true }).click();
  await expect(page.getByText("Hecho. He escrito")).toBeVisible();
  await expect(page.getByTestId("permission-card")).toHaveCount(0);
  const file = join(E2E_TMP, "ws", "nota.txt");
  expect(existsSync(file) && readFileSync(file, "utf8")).toBe("contenido e2e");
});

test("denegar un permiso y cambiar ajustes", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversacion" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversacion" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("escribe no deberia");
  await box.press("Enter");
  await page.getByRole("button", { name: "Denegar" }).click();
  await expect(page.getByText("No pude:")).toBeVisible();

  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByLabel("Modo por defecto").selectOption("accept_edits");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  const settings = await (await fetch(`${ENGINE_URL}/api/settings`, { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } })).json();
  expect(settings.settings.permissions.mode).toBe("accept_edits");
});
