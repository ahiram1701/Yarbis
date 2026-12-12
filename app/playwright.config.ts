import { defineConfig } from "@playwright/test";
import { join } from "node:path";
import { E2E_TMP as tmp, ENGINE_PORT, ENGINE_TOKEN, ENGINE_URL } from "./e2e/env";

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: "http://localhost:1420",
    // En local usamos el Edge instalado; en CI, el Chromium de Playwright.
    channel: process.env.CI ? undefined : "msedge",
    trace: "retain-on-failure",
  },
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
