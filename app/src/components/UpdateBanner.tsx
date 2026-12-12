import { Download } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";

type Channel = "stable" | "beta" | "alpha";
interface UpdateInfo {
  version: string;
  notes?: string | null;
}

const CHECK_EVERY_MS = 6 * 60 * 60 * 1000;
const CHANNEL_KEY = "yarbis.updateChannel";

export const updateChannel = (): Channel => (localStorage.getItem(CHANNEL_KEY) as Channel | null) ?? "alpha";
export const setUpdateChannel = (channel: Channel) => localStorage.setItem(CHANNEL_KEY, channel);

const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const core = await import("@tauri-apps/api/core");
  return core.invoke<T>(cmd, args);
}

/** Comprueba al arrancar y cada 6 h; instala solo con el motor inactivo. */
export function UpdateBanner({ api }: { api: ApiClient }) {
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [state, setState] = useState<"idle" | "waiting" | "installing" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  const check = useCallback(async () => {
    if (!inTauri()) return;
    try {
      setUpdate(await invoke<UpdateInfo | null>("check_update", { channel: updateChannel() }));
    } catch {
      /* sin red o sin release: se reintenta en el siguiente ciclo */
    }
  }, []);

  useEffect(() => {
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [check]);

  const install = useCallback(async () => {
    setState("waiting");
    // Nunca cortar una ejecucion del agente: esperar a que el motor este inactivo.
    for (;;) {
      const health = await api.health().catch(() => null);
      if (health?.idle) break;
      await new Promise((r) => setTimeout(r, 3000));
    }
    setState("installing");
    try {
      await invoke<boolean>("install_update", { channel: updateChannel() });
    } catch (e) {
      setError(String(e));
      setState("error");
    }
  }, [api]);

  if (!update) return null;
  return (
    <div className="flex items-center gap-3 bg-accent/10 px-4 py-2 text-sm" role="status">
      <Download className="size-4 text-accent" />
      <span>Hay una version nueva de Yarbis: {update.version}</span>
      {state === "idle" && (
        <button type="button" className="btn-primary ml-auto" onClick={() => void install()}>
          Actualizar y reiniciar
        </button>
      )}
      {state === "waiting" && <span className="ml-auto text-muted">Esperando a que termine la tarea en curso…</span>}
      {state === "installing" && <span className="ml-auto text-muted">Instalando…</span>}
      {state === "error" && <span className="ml-auto text-danger">{error}</span>}
    </div>
  );
}
