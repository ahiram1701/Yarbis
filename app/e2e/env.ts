import { join } from "node:path";

export const ENGINE_PORT = 8799;
export const ENGINE_URL = `http://127.0.0.1:${ENGINE_PORT}`;
export const ENGINE_TOKEN = "e2e-token";
// El proceso principal fija la carpeta; los workers la heredan por el entorno.
process.env.YARBIS_E2E_TMP ??= join(import.meta.dirname, ".tmp", String(Date.now()));
export const E2E_TMP = process.env.YARBIS_E2E_TMP;
