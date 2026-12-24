import { expect, test, type Page } from "@playwright/test";
import { ENGINE_TOKEN, ENGINE_URL } from "./env";

const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;

// En el movil Intro es salto de linea: siempre con el boton.
const send = (page: Page) => page.getByRole("button", { name: "Enviar", exact: true }).click();

// El WebKit de Windows a veces pierde el texto insertado con el equipo cargado: comprobarlo.
const write = (page: Page, text: string) =>
  expect(async () => {
    const box = page.getByRole("textbox", { name: "Mensaje" });
    await box.fill(text);
    await expect(box).toHaveValue(text, { timeout: 1_000 });
  }).toPass();

async function start(page: Page, first: string) {
  await page.goto(open);
  const menu = page.getByRole("button", { name: "Abrir menú" });
  if (test.info().project.name.startsWith("mobile")) await menu.click();
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await page.getByLabel("Modo de permisos").selectOption("ask"); // otras pruebas cambian el modo por defecto
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await write(page, first);
  await send(page);
  return box;
}

test("escribir mientras trabaja: espera y lo atiende sin cortar lo que hacia", async ({ page }) => {
  const box = await start(page, "tarea larga");
  await expect(page.getByTestId("assistant-message").last()).toContainText("Paso 3.");
  await expect(page.getByRole("button", { name: "Detener" })).toBeVisible();
  await write(page, "y en rojo");
  await send(page);
  await expect(box).toHaveValue("");
  await expect(page.getByTestId("queued-messages")).toContainText("y en rojo");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: y en rojo");
  await expect(page.getByTestId("queued-messages")).toHaveCount(0);
  await expect(page.getByRole("main")).toContainText("Paso 120.");
  await expect(page.getByTestId("user-message")).toHaveText([/tarea larga/, /y en rojo/]);
  await page.reload();
  await expect(page.getByTestId("user-message")).toHaveText([/tarea larga/, /y en rojo/]);
});

test("recargar con mensajes en espera, quitar uno y enviar ya el otro", async ({ page }) => {
  await start(page, "escribe algo de la cola");
  await expect(page.getByTestId("permission-card")).toBeVisible();
  for (const text of ["quitame", "hola ya"]) {
    await write(page, text);
    await send(page);
    await expect(page.getByTestId("queued-messages")).toContainText(text);
  }
  await expect(page.getByTestId("queued-messages")).toContainText("cuando respondas al permiso");
  await page.reload();
  await expect(page.getByTestId("queued-messages").getByRole("listitem")).toHaveText(["quitame", "hola ya"]);
  await expect(page.getByTestId("user-message")).toHaveCount(1);
  await page.getByRole("button", { name: "Quitar mensaje: quitame" }).click();
  await expect(page.getByTestId("queued-messages").getByRole("listitem")).toHaveCount(1);
  await page.getByRole("button", { name: "Enviar ya" }).click();
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola ya");
  await expect(page.getByTestId("permission-card")).toHaveCount(0);
  await expect(page.getByTestId("user-message")).toHaveText([/escribe algo/, /hola ya/]);
});

test("al detener, lo que no leyo vuelve al cuadro; y el borrador sigue al cambiar de conversacion", async ({ page }) => {
  const box = await start(page, "tarea larga");
  await expect(page.getByTestId("assistant-message").last()).toContainText("Paso 3.");
  await write(page, "no llego");
  await send(page);
  await expect(page.getByTestId("queued-messages")).toBeVisible();
  await page.getByRole("button", { name: "Detener" }).click();
  await expect(box).toHaveValue("no llego");
  await expect(page.getByTestId("queued-messages")).toHaveCount(0);
  await expect(page.getByRole("main")).toContainText("Cancelado.");
  if (test.info().project.name.startsWith("mobile")) return;
  const sidebar = page.getByRole("navigation", { name: "Conversaciones" });
  await page.keyboard.press("Control+n");
  await expect(box).toHaveValue("");
  await sidebar.getByText("tarea larga").first().click();
  await expect(box).toHaveValue("no llego");
  await expect(page.getByRole("main")).toContainText("Paso 3."); // lo ya escrito se conserva
});
