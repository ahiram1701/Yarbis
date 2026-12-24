import { expect, test, type Page } from "@playwright/test";
import { ENGINE_TOKEN, ENGINE_URL } from "./env";

const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;
const mobile = () => test.info().project.name.startsWith("mobile");
const menu = async (page: Page) => {
  if (mobile()) await page.getByRole("button", { name: "Abrir menú" }).click();
};
const ask = async (page: Page, text: string) => {
  await page.getByRole("textbox", { name: "Mensaje" }).fill(text);
  await page.getByRole("button", { name: "Enviar", exact: true }).click();
  await expect(page.getByTestId("assistant-message").last()).toContainText(`eco: ${text}`);
};

test("continuar en otra conversacion desde una respuesta anterior", async ({ page }) => {
  await page.goto(open);
  await menu(page);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await ask(page, "primera idea");
  await ask(page, "segunda idea");
  const first = page.getByTestId("assistant-message").first();
  await first.hover();
  await first.getByRole("button", { name: "Continuar en otra conversación" }).click();
  await expect(page.getByRole("heading", { name: /^Rama de/ })).toBeVisible();
  await expect(page.getByTestId("user-message")).toHaveText([/primera idea/]);
  await ask(page, "otro camino");
  await expect(page.getByTestId("user-message")).toHaveText([/primera idea/, /otro camino/]);
});

test("chat temporal: avisa, no sale en la lista y se borra al salir", async ({ page, request }) => {
  await page.goto(open);
  await menu(page);
  const made = page.waitForResponse((r) => r.url().endsWith("/api/conversations") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Chat temporal", exact: true }).click();
  const { id } = (await (await made).json()) as { id: string };
  await expect(page.getByTestId("temporary-notice")).toBeVisible();
  await ask(page, "esto es secreto");
  const auth = { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } };
  const list = (await (await request.get(`${ENGINE_URL}/api/conversations`, auth)).json()) as { id: string }[];
  expect(list.map((c) => c.id)).not.toContain(id);
  expect((await request.get(`${ENGINE_URL}/api/conversations/${id}`, auth)).status()).toBe(200);
  await page.getByRole("button", { name: "Borrar ya" }).click();
  await expect(page.getByTestId("temporary-notice")).toHaveCount(0);
  await expect.poll(async () => (await request.get(`${ENGINE_URL}/api/conversations/${id}`, auth)).status()).toBe(404);
});

test("recargar la pagina borra el chat temporal", async ({ page, request }) => {
  await page.goto(open);
  await menu(page);
  const made = page.waitForResponse((r) => r.url().endsWith("/api/conversations") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Chat temporal", exact: true }).click();
  const { id } = (await (await made).json()) as { id: string };
  await ask(page, "hola");
  await page.reload();
  const auth = { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } };
  await expect.poll(async () => (await request.get(`${ENGINE_URL}/api/conversations/${id}`, auth)).status()).toBe(404);
});

test("una doble pulsacion crea un solo chat temporal", async ({ page }) => {
  test.skip(mobile(), "el menu se cierra con la primera");
  let created = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/api/conversations") && r.method() === "POST") created += 1;
  });
  await page.goto(open);
  await page.getByRole("button", { name: "Chat temporal", exact: true }).dblclick();
  await expect(page.getByTestId("temporary-notice")).toBeVisible();
  await ask(page, "hola");
  expect(created).toBe(1);
  await page.getByRole("button", { name: "Borrar ya" }).click();
});
