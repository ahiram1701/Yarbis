import { Download } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";

type Channel = "stable" | "beta" | "alpha";
interface UpdateInfo {
  version: string;
  notes?: string | null;
}

/** Con Yarbis en la bandeja casi nunca se reabre: se busca a menudo y al mostrar la ventana. */
const CHECK_EVERY_MS = 30 * 60 * 1000;
const CHANNEL_KEY = "yarbis.updateChannel";
const AUTO_KEY = "yarbis.autoUpdate";

export const updateChannel = (): Channel => (localStorage.getItem(CHANNEL_KEY) as Channel | null) ?? "alpha";
export const setUpdateChannel = (channel: Channel) => localStorage.setItem(CHANNEL_KEY, channel);
/** Instalar solo (con la ventana en la bandeja y el motor inactivo). Activado por defecto. */
export const autoUpdate = (): boolean => localStorage.getItem(AUTO_KEY) !== "false";
export const setAutoUpdate = (on: boolean) => localStorage.setItem(AUTO_KEY, String(on));

const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

/** ¿Yarbis esta solo en la bandeja? (la ventana oculta no siempre cambia document.hidden) */
async function windowHidden(): Promise<boolean> {
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window");
    return !(await getCurrentWindow().isVisible());
  } catch {
    return document.visibilityState === "hidden";
  }
}

async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const core = await import("@tauri-apps/api/core");
  return core.invoke<T>(cmd, args);
}

/**
 * Busca actualizaciones al arrancar, cada 30 min, al mostrar la ventana y desde la
 * bandeja. Con la ventana oculta se instala sola (si esta activado); nunca corta una
 * tarea del agente: espera a que el motor este inactivo.
 */
export function UpdateBanner({ api }: { api: ApiClient }) {
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [state, setState] = useState<"idle" | "waiting" | "installing" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const updateRef = useRef<UpdateInfo | null>(null);
  updateRef.current = update;

  const install = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setState("waiting");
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
    } finally {
      busy.current = false;
    }
  }, [api]);

  const check = useCallback(
    async ({ installIfHidden = true } = {}) => {
      if (!inTauri() || busy.current) return;
      try {
        const found = await invoke<UpdateInfo | null>("check_update", { channel: updateChannel() });
        setUpdate(found);
        if (found && installIfHidden && autoUpdate() && (await windowHidden())) void install();
      } catch {
        /* sin red o sin release: se reintenta en el siguiente ciclo */
      }
    },
    [install],
  );

  useEffect(() => {
    if (!inTauri()) return;
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    // Con una version pendiente, mirar cada pocos minutos si ya se cerro la ventana.
    const pending = setInterval(async () => {
      if (updateRef.current && autoUpdate() && !busy.current && (await windowHidden())) void install();
    }, 2 * 60 * 1000);
    const onVisibility = () => void check();
    document.addEventListener("visibilitychange", onVisibility);
    let offTray = () => {};
    void import("@tauri-apps/api/event").then(({ listen }) =>
      listen("tray-check-updates", async () => {
        const found = await invoke<UpdateInfo | null>("check_update", { channel: updateChannel() }).catch(() => null);
        setUpdate(found);
        if (found) void install(); // lo pidio el usuario desde la bandeja
      }).then((off) => (offTray = off)),
    );
    return () => {
      clearInterval(timer);
      clearInterval(pending);
      document.removeEventListener("visibilitychange", onVisibility);
      offTray();
    };
  }, [check, install]);

  if (!update) return null;
  return (
    <div className="flex items-center gap-3 bg-accent/10 px-4 py-2 text-sm" role="status">
      <Download className="size-4 text-accent" />
      <span>
        Hay una versión nueva de Yarbis: {update.version}
        {autoUpdate() && state === "idle" && <span className="text-muted"> · se instalara sola cuando la cierres</span>}
      </span>
      {state === "idle" && (
        <button type="button" className="btn-primary ml-auto" onClick={() => void install()}>
          Actualizar ahora
        </button>
      )}
      {state === "waiting" && <span className="ml-auto text-muted">Esperando a que termine la tarea en curso…</span>}
      {state === "installing" && <span className="ml-auto text-muted">Instalando… Yarbis se reabrira solo.</span>}
      {state === "error" && <span className="ml-auto text-danger">{error}</span>}
    </div>
  );
}
