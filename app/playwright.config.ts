import { defineConfig, devices } from "@playwright/test";
import { join } from "node:path";
import { E2E_TMP as tmp, ENGINE_PORT, ENGINE_TOKEN, ENGINE_URL } from "./e2e/env";

export default defineConfig({
  testDir: "e2e",
  // En local la primera carga compila la interfaz: con el equipo ocupado tarda.
  timeout: process.env.CI ? 30_000 : 90_000,
  expect: { timeout: process.env.CI ? 5_000 : 15_000 },
  retries: process.env.CI ? 1 : 0,
  // Todas comparten un motor (ajustes y lista de conversaciones): de una en una.
  workers: 1,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: "http://localhost:1420",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      testIgnore: /mobile\.spec/,
      // En local usamos el Edge instalado; en CI, el Chromium de Playwright.
      use: { channel: process.env.CI ? undefined : "msedge" },
    },
    // Safari en iPhone (la PWA movil): WebKit dibuja distinto que Chromium.
    { name: "mobile-webkit", testMatch: /(mobile|queue|branch)\.spec/, use: { ...devices["iPhone 15"] } },
  ],
  webServer: [
    {
      command: `uv run --project ../engine yarbis serve --fake-provider --port ${ENGINE_PORT} --token ${ENGINE_TOKEN} --home "${join(tmp, "home")}" --workspace "${join(tmp, "ws")}"`,
      url: `${ENGINE_URL}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    { command: "pnpm exec vite --port 1420 --strictPort", url: "http://localhost:1420", reuseExistingServer: !process.env.CI },
  ],
});
