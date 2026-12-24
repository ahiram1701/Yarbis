import { expect, test } from "@playwright/test";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { E2E_TMP, ENGINE_TOKEN, ENGINE_URL } from "./env";

const open = `/?engine=${encodeURIComponent(ENGINE_URL)}&token=${ENGINE_TOKEN}`;

test("chat con streaming, permiso aprobado y reanudacion", async ({ page }) => {
  await page.goto(open);
  await expect(page).not.toHaveURL(/token=/); // el token no se queda en la barra
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();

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
  await expect(page.getByRole("main").getByText("Hecho. He escrito")).toBeVisible();
  await expect(page.getByTestId("permission-card")).toHaveCount(0);
  const file = join(E2E_TMP, "ws", "nota.txt");
  expect(existsSync(file) && readFileSync(file, "utf8")).toBe("contenido e2e");
});

test("regenerar la ultima respuesta la sustituye en vez de anadir otra", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("hola regenerar");
  await box.press("Enter");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola regenerar");

  await page.getByRole("button", { name: "Regenerar respuesta" }).click();
  await expect(page.getByTestId("assistant-message")).toHaveCount(1);
  await expect(page.getByTestId("assistant-message")).toContainText("eco: hola regenerar");
  await expect(page.getByRole("button", { name: "Regenerar respuesta" })).toBeVisible();
  await expect(page.getByTestId("user-message")).toHaveCount(1);

  // Tras recargar, el motor tiene lo mismo: un turno, no dos.
  await page.reload();
  await expect(page.getByTestId("assistant-message")).toHaveCount(1);
  await expect(page.getByTestId("user-message")).toHaveCount(1);
});

test("denegar un permiso y cambiar ajustes", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("escribe no deberia");
  await box.press("Enter");
  await page.getByRole("button", { name: "Denegar" }).click();
  await expect(page.getByRole("main").getByText("No pude:")).toBeVisible();

  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Permisos" }).click();
  await page.getByRole("radiogroup", { name: "Modo por defecto" }).getByRole("radio", { name: /Aceptar ediciones/ }).click();
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  const settings = await (await fetch(`${ENGINE_URL}/api/settings`, { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } })).json();
  expect(settings.settings.permissions.mode).toBe("accept_edits");
});

test("ver el diff de una ejecucion, revertirla y gestionar la memoria", async ({ page }) => {
  const file = join(E2E_TMP, "ws", "nota.txt");
  const before = existsSync(file) ? readFileSync(file, "utf8") : null;
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await page.getByLabel("Modo de permisos").selectOption("accept_edits");

  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("escribe version nueva");
  await box.press("Enter");
  const card = page.getByTestId("changes-card");
  await expect(card).toContainText("nota.txt");
  await card.getByRole("button", { name: "nota.txt" }).click();
  await expect(page.getByTestId("diff")).toContainText("+version nueva");
  expect(readFileSync(file, "utf8")).toBe("version nueva");

  await card.getByRole("button", { name: "Revertir" }).click();
  await card.getByRole("button", { name: "Sí, revertir" }).click();
  await expect(page.getByTestId("changes-card")).toHaveCount(0);
  expect(existsSync(file) ? readFileSync(file, "utf8") : null).toBe(before);

  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Memoria" }).click();
  await page.getByLabel("Nuevo recuerdo").fill("Prefiere el modo oscuro");
  await page.getByRole("button", { name: "Añadir", exact: true }).click();
  const list = page.getByRole("list", { name: "Recuerdos" });
  await expect(list).toContainText("Prefiere el modo oscuro");
  await page.getByLabel("Buscar en la memoria").fill("oscuro");
  await expect(list.getByRole("listitem")).toHaveCount(1);
});

test("un subagente trabaja y su tarjeta muestra el resultado", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("delega revisa el README");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText("Resultado: Subagente informa: revisa el README")).toBeVisible();
  const card = page.getByTestId("subagent-card");
  await expect(card).toContainText("explorer");
  await card.getByRole("button").click();
  await expect(card).toContainText("Subagente informa: revisa el README");
});

test("forjar una herramienta, aprobarla en ajustes y usarla", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("forja");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText(/CUARENTENA/)).toBeVisible({ timeout: 30_000 });

  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Forja" }).click();
  const tool = page.getByTestId("forged-tool").filter({ hasText: "shout" });
  await expect(tool).toContainText("en cuarentena");
  await tool.getByRole("button").first().click();
  await expect(tool).toContainText("text.upper()");
  page.once("dialog", (d) => void d.accept());
  await tool.getByRole("button", { name: "Aprobar" }).click();
  await expect(tool).toContainText("aprobada");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await box.fill("grita hola mundo");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText("Resultado: HOLA MUNDO")).toBeVisible({ timeout: 30_000 });
});

test("conectar un servidor MCP, ver skills e instalar un plugin", async ({ page }) => {
  // Servidor MCP stdio real con el Python del entorno del motor.
  const script = join(E2E_TMP, "mcp_echo.py");
  writeFileSync(
    script,
    ["from mcp.server.mcpserver import MCPServer", "s = MCPServer('echo')", "@s.tool()", "def echo(text: str) -> str:", "    return text", "s.run('stdio')", ""].join("\n"),
  );
  const venv = resolve(import.meta.dirname, "..", "..", "engine", ".venv");
  const python = process.platform === "win32" ? join(venv, "Scripts", "python.exe") : join(venv, "bin", "python");
  const plugin = join(E2E_TMP, "plugin-src");
  mkdirSync(join(plugin, "skills", "saludo"), { recursive: true });
  writeFileSync(join(plugin, "yarbis-plugin.json"), JSON.stringify({ name: "e2e-plugin", version: "0.1.0" }));
  writeFileSync(join(plugin, "skills", "saludo", "SKILL.md"), ["---", "name: saludo", "description: Saluda bonito", "---", "Di hola.", ""].join("\n"));

  await page.goto(open);
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Extensiones" }).click();
  await expect(page.getByRole("list", { name: "Skills" })).toContainText("forjar-herramienta");

  await page.getByText("Servidor personalizado (JSON)").click();
  await page.getByLabel("Servidor MCP personalizado").fill(JSON.stringify({ name: "echo", command: python, args: [script], risk: "read" }));
  await page.getByRole("button", { name: "Añadir servidor personalizado" }).click();
  await page.getByRole("button", { name: "Guardar" }).click();
  const server = page.getByTestId("mcp-server").filter({ hasText: "echo" });
  await expect(server).toContainText("conectado", { timeout: 60_000 });
  await expect(server).toContainText("1 herramientas");
  const tools = await (await fetch(`${ENGINE_URL}/api/tools`, { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } })).json();
  expect(tools.map((t: { name: string }) => t.name)).toContain("mcp__echo__echo");

  await page.getByLabel("Origen del plugin").fill(plugin);
  await page.getByRole("button", { name: "Instalar" }).click();
  await expect(page.getByTestId("plugin")).toContainText("e2e-plugin");
  await expect(page.getByRole("list", { name: "Skills" })).toContainText("saludo");
});

test("adjuntar un documento y trabajar dentro de un proyecto", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await page.getByLabel("Elegir ficheros").setInputFiles({ name: "informe.md", mimeType: "text/markdown", buffer: Buffer.from("# Ventas\nSubieron un 20%.") });
  await expect(page.getByLabel("Adjuntos pendientes")).toContainText("informe.md");
  await expect(page.getByRole("button", { name: "Quitar informe.md" })).toBeVisible(); // subida terminada
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("resume esto");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText(/Recibido: informe\.md \(\d+ caracteres\)/)).toBeVisible();
  await expect(page.getByTestId("attachment-chip")).toContainText("informe.md");

  await page.getByRole("button", { name: "Crear proyecto" }).click();
  await page.getByLabel("Nombre del proyecto").fill("Mi proyecto");
  await page.getByLabel("Nombre del proyecto").press("Enter");
  await expect(page.getByRole("heading", { name: "Proyecto: Mi proyecto" })).toBeVisible();
  await page.getByLabel("Instrucciones del proyecto").fill("Responde siempre en tono formal.");
  await page.getByRole("button", { name: "Guardar proyecto" }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  await page.getByLabel("Añadir ficheros al proyecto").setInputFiles({ name: "glosario.txt", mimeType: "text/plain", buffer: Buffer.from("Yarbis: asistente personal.") });
  await expect(page.getByRole("list", { name: "Ficheros del proyecto" })).toContainText("glosario.txt");
  await page.getByRole("button", { name: "Cerrar proyecto" }).click();

  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await box.fill("proyecto?");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText("Proyecto activo: Mi proyecto")).toBeVisible();
  await page.getByRole("button", { name: "Todas las conversaciones" }).click();
  await expect(page.getByRole("navigation", { name: "Conversaciones" })).toContainText("resume esto");
});

test("crear artefactos html, react y markdown y verlos en el panel", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });

  await box.fill("artefacto html");
  await box.press("Enter");
  const panel = page.getByRole("complementary", { name: "Artefacto" });
  await expect(panel.getByRole("heading", { name: "Saludo" })).toBeVisible();
  await expect(page.frameLocator('[data-testid="artifact-frame"]').locator("#t")).toHaveText("Hola desde un artefacto");
  await panel.getByRole("button", { name: "Código" }).click();
  await expect(panel.getByTestId("artifact-code")).toContainText("<h1 id='t'>");

  await box.fill("artefacto react");
  await box.press("Enter");
  await expect(panel.getByRole("heading", { name: "Contador" })).toBeVisible();
  await panel.getByRole("button", { name: "Vista" }).click();
  const counter = page.frameLocator('[data-testid="artifact-frame"]').getByRole("button");
  await expect(counter).toHaveText("Pulsado 0 veces", { timeout: 15000 });
  await counter.click();
  await expect(counter).toHaveText("Pulsado 1 veces");

  await box.fill("artefacto markdown");
  await box.press("Enter");
  await expect(panel.getByRole("heading", { name: "Notas", level: 2 })).toBeVisible();
  await expect(panel.getByRole("listitem").first()).toHaveText("uno");

  await panel.getByRole("button", { name: "Cerrar artefacto" }).click();
  await expect(panel).toBeHidden();
  await page.getByTestId("artifact-card").filter({ hasText: "Saludo" }).click();
  await expect(panel.getByRole("heading", { name: "Saludo" })).toBeVisible();

  // Los tres, desde la cabecera de la conversacion.
  await panel.getByRole("button", { name: "Cerrar artefacto" }).click();
  await page.getByRole("button", { name: /^Artefactos de esta conversación \(3/ }).click();
  const list = page.getByRole("dialog", { name: "Artefactos de esta conversación" });
  await expect(list.getByTestId("conversation-artifact")).toHaveCount(3);
  await list.getByTestId("conversation-artifact").filter({ hasText: "Notas" }).click();
  await expect(panel.getByRole("heading", { name: "Notas", level: 2 })).toBeVisible();
});

test("apps con datos guardados, exportar a Word y galeria de artefactos", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  const panel = page.getByRole("complementary", { name: "Artefacto" });

  // App React con recharts y window.yarbis.storage: cuenta sus visitas.
  await box.fill("artefacto app");
  await box.press("Enter");
  const frame = page.frameLocator('[data-testid="artifact-frame"]');
  await expect(frame.locator("#visitas")).toHaveText("Visitas: 1", { timeout: 15000 });
  await expect(frame.locator(".recharts-bar-rectangle").first()).toBeVisible();

  await box.fill("artefacto informe");
  await box.press("Enter");
  await expect(panel.getByRole("heading", { name: "Ventas", level: 2 })).toBeVisible();
  await panel.getByRole("button", { name: "Exportar artefacto" }).click();
  await expect(page.getByRole("menuitem", { name: "Excel (.xlsx)" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "Word (.docx)" }).click();
  expect((await download).suggestedFilename()).toBe("Ventas.docx");

  // Galeria: la app vuelve a abrirse con sus datos (segunda visita).
  await page.getByRole("button", { name: "Artefactos", exact: true }).click();
  const items = page.getByTestId("gallery-item");
  await expect(items.filter({ hasText: "Visitas" }).first()).toBeVisible();
  await items.filter({ hasText: "Visitas" }).first().getByRole("button", { name: "Fijar" }).click();
  await expect(items.first()).toContainText("Visitas");
  await items.first().getByRole("button").first().click();
  await expect(frame.locator("#visitas")).toHaveText("Visitas: 2", { timeout: 15000 });
});

test("crear una tarea programada, ejecutarla y ver el aviso", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Proactivo y Telegram" }).click();
  await page.getByRole("button", { name: "Añadir tarea" }).click();
  await page.getByLabel("Nombre de la tarea").fill("Resumen matinal");
  await page.getByLabel("Instrucciones de la tarea").fill("resume el dia");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  await page.getByRole("button", { name: "Ejecutar Resumen matinal ahora" }).click();
  await expect(page.getByText("Tarea lanzada")).toBeVisible();

  const bell = page.getByRole("complementary").getByRole("button", { name: /^Notificaciones/ });
  await expect(async () => {
    await bell.click();
    await expect(page.getByRole("dialog", { name: "Avisos" })).toContainText("Tarea: Resumen matinal", { timeout: 1000 });
  }).toPass({ timeout: 15000 });
  await page.getByRole("dialog", { name: "Avisos" }).getByRole("button", { name: /Tarea: Resumen matinal/ }).click();
  await expect(page.getByRole("heading", { name: "Tarea: Resumen matinal" })).toBeVisible();
  await expect(page.getByTestId("assistant-message").last()).toContainText("resume el dia");
});

test("emparejar un movil con QR y usar la app en pantalla estrecha", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Móvil" }).click();
  await page.getByLabel("Activar acceso móvil").check();
  await page.getByLabel("IP de la red (HTTP)").check();
  const ip = page.getByLabel("IP de escucha");
  await expect(ip.locator("option")).not.toHaveCount(1, { timeout: 5000 }).catch(() => {});
  const options = await ip.locator("option").allTextContents();
  test.skip(options.length < 2, "Sin interfaces de red");
  await ip.selectOption({ index: 1 });
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  await expect(page.getByTestId("remote-status")).toContainText(/reinicia/i);
  await page.getByRole("button", { name: "Emparejar un móvil" }).click();
  await expect(page.getByAltText("QR de emparejado")).toBeVisible();
  await page.getByRole("button", { name: "Revocar acceso" }).click();
  await expect(page.getByRole("button", { name: "Emparejar un móvil" })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 800 });
  await expect(page.getByRole("navigation", { name: "Conversaciones" })).toBeHidden();
  await page.getByRole("button", { name: "Abrir menú" }).click();
  await expect(page.getByRole("navigation", { name: "Conversaciones" })).toBeVisible();
});

test("lo que se hace en otro dispositivo aparece en vivo", async ({ page, request }) => {
  await page.goto(open);
  const auth = { Authorization: `Bearer ${ENGINE_TOKEN}` };
  await expect(page.getByRole("button", { name: "Ajustes" })).toBeVisible();
  // El "movil" crea una conversacion y escribe en ella por la API.
  const created = await request.post(`${ENGINE_URL}/api/conversations`, { headers: auth, data: { title: "Desde el movil" } });
  const conv = (await created.json()) as { id: string };
  const nav = page.getByRole("navigation", { name: "Conversaciones" });
  await expect(nav).toContainText("Desde el movil"); // sin recargar
  await nav.getByText("Desde el movil").click();
  await expect(page.getByRole("heading", { name: "Desde el movil" })).toBeVisible();
  await request.post(`${ENGINE_URL}/api/conversations/${conv.id}/messages`, { headers: auth, data: { text: "hola desde el movil" } });
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola desde el movil");
});

test("elegir el modelo de una conversacion y el modelo por defecto", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const picker = page.getByRole("button", { name: "Modelo de esta conversación" });
  await expect(picker).toContainText("Por defecto");
  await picker.click();
  await page.getByRole("combobox", { name: "Buscar modelo" }).fill("gpt-5-mini");
  await page.getByRole("option", { name: /gpt-5-mini/ }).click();
  await expect(picker).toContainText("gpt-5-mini");
  // Se guarda en la conversacion (sobrevive a recargar).
  await page.reload();
  await expect(page.getByRole("button", { name: "Modelo de esta conversación" })).toContainText("gpt-5-mini");

  // Un modelo escrito a mano y el modelo por defecto en Ajustes.
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Modelos" }).click();
  await page.getByRole("button", { name: "Modelo por defecto" }).click();
  await page.getByRole("combobox", { name: "Buscar modelo" }).fill("mi-modelo:latest");
  await page.getByRole("combobox", { name: "Buscar modelo" }).press("Enter");
  await expect(page.getByRole("button", { name: "Modelo por defecto" })).toContainText("mi-modelo:latest");
  await expect(page.getByText("Cambios sin guardar")).toBeVisible();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  const settings = await (await fetch(`${ENGINE_URL}/api/settings`, { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } })).json();
  const def = settings.settings.providers.find((p: { id: string }) => p.id === settings.settings.default_provider);
  expect(def.default_model).toBe("mi-modelo:latest");

  // Proveedor compatible con OpenAI nuevo.
  await page.getByText("Añadir proveedor compatible con OpenAI").click();
  await page.getByRole("button", { name: "LM Studio" }).click();
  await page.getByRole("button", { name: /Añadir \(y luego Guardar\)/ }).click();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  await expect(page.getByTestId("provider").filter({ has: page.getByLabel("URL de lmstudio") })).toBeVisible();
});

test("personalizar tema, acento, texto y el asistente", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Apariencia" }).click();
  await page.getByRole("radio", { name: "Medianoche" }).click();
  await page.getByRole("radiogroup", { name: "Modo" }).getByRole("radio", { name: "Oscuro" }).click();
  await page.getByRole("radio", { name: "Acento #2563eb" }).click();
  await page.getByRole("radiogroup", { name: "Densidad" }).getByRole("radio", { name: "Compacta" }).click();
  await page.getByLabel("Nombre del asistente").fill("Jarvis");
  await page.getByRole("radio", { name: "Avatar 🦊" }).click();
  // Vista previa al momento, antes de guardar.
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();

  await page.reload();
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "dark");
  await expect(page.getByTestId("assistant-name")).toHaveText("Jarvis");
  const vars = await html.evaluate((el) => ({
    bg: el.style.getPropertyValue("--color-bg"),
    accent: el.style.getPropertyValue("--color-accent"),
    spacing: el.style.getPropertyValue("--spacing"),
  }));
  expect(vars).toEqual({ bg: "#0f1222", accent: "#2563eb", spacing: "0.2rem" });
  await expect(page).toHaveTitle("Jarvis");

  // Cambiar sin guardar y salir: se revierte.
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Apariencia" }).click();
  await page.getByRole("radiogroup", { name: "Modo" }).getByRole("radio", { name: "Claro" }).click();
  await expect(html).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Cerrar ajustes" }).click();
  await expect(html).toHaveAttribute("data-theme", "dark");

  // Restablecer para no afectar a otras pruebas.
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Apariencia" }).click();
  await page.getByRole("button", { name: "Restablecer la apariencia" }).click();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
});

test("elegir el icono de la app y que lo use la app del celular", async ({ page }) => {
  await page.goto(open);
  await expect(page.getByTestId("orb-logo").first()).toBeVisible();
  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Apariencia" }).click();
  const icons = page.getByRole("radiogroup", { name: "Icono de la app" });
  await icons.getByRole("radio", { name: "Oscuro" }).click();
  await expect(page.getByTestId("app-icon-preview")).toBeVisible();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();

  const manifest = await (await fetch(`${ENGINE_URL}/manifest.json`)).json();
  const src: string = manifest.icons[1].src;
  expect(src).toMatch(/^\/app-icon-512\.png\?v=\d+$/);
  const png = await fetch(`${ENGINE_URL}${src}`);
  expect(png.headers.get("content-type")).toBe("image/png");
  const bytes = new Uint8Array(await png.arrayBuffer());
  const view = new DataView(bytes.buffer);
  expect([view.getUint32(16), view.getUint32(20)]).toEqual([512, 512]); // ancho y alto (IHDR)
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", /app-icon-192\.png\?v=/);

  // Volver al orbe quita el icono propio.
  await icons.getByRole("radio", { name: "Orbe" }).click();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
  expect((await fetch(`${ENGINE_URL}/app-icon-512.png`)).status).toBe(404);
});

test("Yarbis abre con el tema Océano por defecto", async ({ page }) => {
  await page.goto(open);
  const settings = await (await fetch(`${ENGINE_URL}/api/settings`, { headers: { Authorization: `Bearer ${ENGINE_TOKEN}` } })).json();
  expect(settings.settings.appearance.preset).toBe("oceano");
  const bg = await page.locator("html").evaluate((el) => el.style.getPropertyValue("--color-bg"));
  expect(["#f2f7f9", "#0c171c"]).toContain(bg);
});

test("renombrar conversaciones desde la barra lateral y la cabecera", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("hola renombrar");
  await box.press("Enter");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola renombrar");

  // Cabecera: clic en el titulo, escribir e Intro.
  await page.getByRole("heading", { name: "hola renombrar" }).getByRole("button").click();
  const input = page.getByLabel("Nuevo nombre de la conversación");
  await input.fill("Plan de viaje");
  await input.press("Enter");
  await expect(page.getByRole("heading", { name: "Plan de viaje" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Conversaciones" });
  await expect(nav).toContainText("Plan de viaje");

  // Barra lateral: menu «⋯» → Renombrar; Esc cancela sin cambiar nada.
  await nav.getByRole("button", { name: "Más acciones para Plan de viaje" }).click();
  await page.getByRole("menuitem", { name: /Renombrar/ }).click();
  await page.getByLabel("Nuevo nombre de la conversación").press("Escape");
  await expect(nav).toContainText("Plan de viaje");
  await nav.getByRole("button", { name: "Más acciones para Plan de viaje" }).click();
  await page.getByRole("menuitem", { name: /Renombrar/ }).click();
  await page.getByLabel("Nuevo nombre de la conversación").fill("Vacaciones 2027");
  await page.getByLabel("Nuevo nombre de la conversación").press("Enter");
  await expect(page.getByRole("heading", { name: "Vacaciones 2027" })).toBeVisible();

  // Se queda tras recargar (lo guarda el motor).
  await page.reload();
  await expect(nav).toContainText("Vacaciones 2027");
});

test("permitir siempre guarda la regla y la siguiente vez no pregunta", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await page.getByLabel("Modo de permisos").selectOption("ask");
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("escribe siempre e2e");
  await box.press("Enter");
  const card = page.getByTestId("permission-card");
  await expect(card).toContainText("write_file(nota.txt)");
  await card.getByRole("button", { name: "Permitir siempre" }).click();
  await expect(page.getByRole("main").getByText("Hecho. He escrito")).toBeVisible();

  await box.fill("escribe otra vez e2e");
  await box.press("Enter");
  await expect(page.getByRole("main").getByText("Hecho. He escrito")).toHaveCount(2);
  await expect(page.getByTestId("permission-card")).toHaveCount(0);

  await page.getByRole("button", { name: "Ajustes" }).click();
  await page.getByRole("navigation", { name: "Secciones de ajustes" }).getByRole("button", { name: "Permisos" }).click();
  const allow = page.getByTestId("rules-allow");
  await expect(allow).toContainText("write_file(nota.txt)");
  await allow.getByRole("button", { name: "Quitar write_file(nota.txt)" }).click();
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Guardado.")).toBeVisible();
});

test("editar tu ultimo mensaje, buscar en mensajes y el menu de la cabecera", async ({ page }) => {
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("hola ornitorrinco");
  await box.press("Enter");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola ornitorrinco");
  // Separador del dia y hora del mensaje.
  await expect(page.getByRole("separator", { name: "Hoy" })).toBeVisible();

  // Editar: cambia el texto y la respuesta se vuelve a pedir (un solo turno).
  await page.getByTestId("user-message").hover();
  await page.getByRole("button", { name: "Editar mensaje" }).click();
  await page.getByRole("textbox", { name: "Editar mensaje" }).fill("hola equidna");
  await page.getByRole("button", { name: "Enviar de nuevo" }).click();
  await expect(page.getByTestId("assistant-message")).toHaveCount(1);
  await expect(page.getByTestId("assistant-message")).toContainText("eco: hola equidna");
  await expect(page.getByTestId("user-message")).toContainText("hola equidna");

  // Buscar dentro de la conversacion (Ctrl+F).
  await page.keyboard.press("Control+f");
  await page.getByRole("searchbox", { name: "Buscar en esta conversación" }).fill("equidna");
  // Cuenta cada aparicion, empieza por la mas reciente y la resalta en el texto.
  await expect(page.getByTestId("chat-search-count")).toHaveText("2 de 2");
  expect(await page.evaluate(() => [CSS.highlights.get("chat-search")?.size, CSS.highlights.get("chat-search-current")?.size])).toEqual([2, 1]);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("chat-search-count")).toHaveText("1 de 2");
  // Filtrar por quien lo escribio.
  await page.getByRole("radio", { name: "Yarbis" }).click();
  await expect(page.getByTestId("chat-search-count")).toHaveText("1 de 1");
  await page.getByRole("button", { name: "Cerrar búsqueda" }).click();

  // Buscar en mensajes desde la barra lateral (sin tildes ni mayusculas).
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  await expect(box).toBeFocused(); // el chat nuevo toma el foco: antes, el texto acabaria en el
  await page.getByRole("searchbox", { name: "Buscar conversaciones" }).fill("EQUIDNA");
  const hits = page.getByTestId("message-hits");
  await expect(hits).toContainText("equidna");
  await hits.getByRole("button").first().click();
  await expect(page.getByTestId("chat-search")).toBeVisible();
  await expect(page.getByTestId("user-message")).toContainText("hola equidna");

  // Menu «⋯» de la cabecera: fijar y borrar con confirmacion.
  const header = page.locator("header");
  await header.getByRole("button", { name: /Más acciones/ }).click();
  await page.getByRole("menuitem", { name: "Fijar arriba" }).click();
  await expect(page.getByRole("region", { name: "Fijadas" }).or(page.locator("section[aria-label=Fijadas]"))).toBeVisible();
  await header.getByRole("button", { name: /Más acciones/ }).click();
  await page.getByRole("menuitem", { name: "Borrar" }).click();
  await expect(page.getByRole("menu")).toContainText("No se puede deshacer");
  await page.getByRole("menuitem", { name: "Cancelar" }).click();
});

test("seguimientos: crear, ejecutar ya, marca en el chat y los que crea Yarbis", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto(open);
  await page.getByRole("button", { name: "Crear conversación" }).click();
  await expect(page.getByRole("heading", { name: "Nueva conversación" })).toBeVisible();
  const box = page.getByRole("textbox", { name: "Mensaje" });
  await box.fill("hola seguimiento");
  await box.press("Enter");
  await expect(page.getByTestId("assistant-message").last()).toContainText("eco: hola seguimiento");

  // Crear a mano desde el reloj de la cabecera.
  await page.getByRole("button", { name: "Dar seguimiento" }).click();
  const dialog = page.getByTestId("followup-dialog");
  await dialog.getByRole("button", { name: "Mañana 9:00" }).click();
  await dialog.getByPlaceholder("Da seguimiento a lo que hablamos.").fill("la entrevista");
  await dialog.getByRole("button", { name: "Programar" }).click();
  const chip = page.getByTestId("followup-chip");
  await expect(chip).toContainText("mañana 9:00");
  await expect(chip).toContainText("Recordar: la entrevista");
  await expect(page.getByTestId("row-followup")).toHaveCount(1);

  // Ejecutar ya: marca de seguimiento (no burbuja tuya) y la pregunta de Yarbis.
  await chip.getByRole("button", { name: "Ejecutar ahora" }).click();
  await expect(page.getByTestId("followup-marker")).toContainText("recordar: la entrevista");
  await expect(page.getByTestId("assistant-message").last()).toContainText("¿Como te fue con la entrevista?");
  await expect(page.getByTestId("user-message")).toHaveCount(1);
  await expect(page.getByTestId("followup-chip")).toHaveCount(0); // era de una sola vez

  // Yarbis lo crea por su cuenta («recuérdame…»).
  await box.fill("recuérdame llamar al dentista");
  await box.press("Enter");
  await expect(page.getByTestId("followup-chip")).toContainText("llamar al dentista");
  await expect(page.getByTestId("followup-chip").getByLabel("Lo creó Yarbis")).toBeVisible();

  // Cancelar.
  await page.getByTestId("followup-chip").getByRole("button", { name: "Cancelar seguimiento" }).click();
  await expect(page.getByTestId("followup-chip")).toHaveCount(0);
  await expect(page.getByTestId("row-followup")).toHaveCount(0);
});
