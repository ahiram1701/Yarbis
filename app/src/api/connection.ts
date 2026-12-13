export interface EngineConnection {
  baseUrl: string;
  token: string;
}

const SESSION_KEY = "yarbis.engine";
// Movil/PWA: la conexion se guarda para que la app instalada siga emparejada al reabrirla.
const PAIRED_KEY = "yarbis.paired";

function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/** El motor sirve esta misma pagina (movil por Tailscale/LAN): API en el mismo origen. */
function sameOrigin(baseUrl: string): boolean {
  try {
    return new URL(baseUrl).origin === window.location.origin;
  } catch {
    return false;
  }
}

function readParams(): URLSearchParams {
  // El emparejado moderno usa el fragmento (#token=...), que nunca viaja al servidor;
  // se acepta tambien la query (?engine=&token=) de versiones anteriores y del desarrollo.
  const merged = new URLSearchParams(window.location.search);
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  for (const [key, value] of hash) merged.set(key, value);
  return merged;
}

function cleanUrl() {
  const params = new URLSearchParams(window.location.search);
  params.delete("token");
  params.delete("engine");
  const query = params.toString();
  window.history.replaceState(null, "", window.location.pathname + (query ? `?${query}` : ""));
}

/** Olvida el emparejado (token revocado): la proxima carga pide escanear de nuevo. */
export function forgetConnection() {
  localStorage.removeItem(PAIRED_KEY);
  sessionStorage.removeItem(SESSION_KEY);
}

export function isPaired(): boolean {
  return localStorage.getItem(PAIRED_KEY) !== null;
}

/**
 * Donde esta el motor:
 * - En la app de escritorio, Tauri lo arranca y nos da puerto y token.
 * - En el movil: el QR abre `https://<equipo>/#token=...` (mismo origen) y se recuerda.
 * - En el navegador (desarrollo/e2e): `?engine=http://127.0.0.1:PUERTO&token=...`
 *   (se guarda en sessionStorage) o VITE_ENGINE_URL / VITE_ENGINE_TOKEN.
 */
export async function resolveConnection(): Promise<EngineConnection> {
  if (isTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<EngineConnection>("engine_connection");
  }
  const params = readParams();
  const tokenFromUrl = params.get("token");
  if (tokenFromUrl) {
    const engine = params.get("engine") ?? window.location.origin;
    const conn = { baseUrl: engine.replace(/\/$/, ""), token: tokenFromUrl };
    cleanUrl();
    if (sameOrigin(conn.baseUrl)) localStorage.setItem(PAIRED_KEY, JSON.stringify(conn));
    else sessionStorage.setItem(SESSION_KEY, JSON.stringify(conn));
    return conn;
  }
  const stored = sessionStorage.getItem(SESSION_KEY) ?? localStorage.getItem(PAIRED_KEY);
  if (stored) return JSON.parse(stored) as EngineConnection;
  const envUrl = import.meta.env.VITE_ENGINE_URL as string | undefined;
  const envToken = import.meta.env.VITE_ENGINE_TOKEN as string | undefined;
  if (envUrl && envToken) return { baseUrl: envUrl, token: envToken };
  throw new Error(
    window.location.protocol === "https:" || !["localhost", "127.0.0.1"].includes(window.location.hostname)
      ? "Este dispositivo no esta emparejado. En Yarbis (escritorio) ve a Ajustes → Movil y escanea el QR."
      : "No se a que motor conectar. Abre la app de escritorio o usa ?engine=http://127.0.0.1:PUERTO&token=TOKEN",
  );
}
