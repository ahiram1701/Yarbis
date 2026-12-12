export interface EngineConnection {
  baseUrl: string;
  token: string;
}

const STORAGE_KEY = "yarbis.engine";

function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/**
 * Donde esta el motor:
 * - En la app de escritorio, Tauri lo arranca y nos da puerto y token.
 * - En el navegador (desarrollo/e2e): `?engine=http://127.0.0.1:PUERTO&token=...`
 *   (se guarda en sessionStorage) o VITE_ENGINE_URL / VITE_ENGINE_TOKEN.
 */
export async function resolveConnection(): Promise<EngineConnection> {
  if (isTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<EngineConnection>("engine_connection");
  }
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("engine");
  const tokenFromUrl = params.get("token");
  if (fromUrl && tokenFromUrl) {
    const conn = { baseUrl: fromUrl.replace(/\/$/, ""), token: tokenFromUrl };
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(conn));
    params.delete("token");
    params.delete("engine");
    const query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? `?${query}` : ""));
    return conn;
  }
  const stored = sessionStorage.getItem(STORAGE_KEY);
  if (stored) return JSON.parse(stored) as EngineConnection;
  const envUrl = import.meta.env.VITE_ENGINE_URL as string | undefined;
  const envToken = import.meta.env.VITE_ENGINE_TOKEN as string | undefined;
  if (envUrl && envToken) return { baseUrl: envUrl, token: envToken };
  throw new Error(
    "No se a que motor conectar. Abre la app de escritorio o usa ?engine=http://127.0.0.1:PUERTO&token=TOKEN",
  );
}
