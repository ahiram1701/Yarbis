import { Download, RefreshCw } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { UpdateStatus } from "../api/types";

type Channel = "stable" | "beta" | "alpha";
type InstallState = "idle" | "waiting" | "installing" | "error";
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

/** En el escritorio busca e instala; en el movil (PWA) muestra lo que encontro el escritorio. */
export function UpdateBanner({ api }: { api: ApiClient }) {
  return inTauri() ? <DesktopUpdates api={api} /> : <RemoteUpdates api={api} />;
}

function Banner({ version, children }: { version: string; children: ReactNode }) {
  // pl-14 en el movil: deja sitio al boton del menu (fijo arriba a la izquierda).
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 bg-accent/10 py-2 pr-4 pl-14 text-sm md:pl-4" role="status">
      <Download className="size-4 shrink-0 text-accent" />
      <span>Hay una versión nueva de Yarbis: {version}</span>
      {children}
    </div>
  );
}

function StateLine({ state, error }: { state: InstallState; error?: string | null }) {
  if (state === "waiting") return <span className="ml-auto text-muted">Esperando a que termine la tarea en curso…</span>;
  if (state === "installing") return <span className="ml-auto text-muted">Instalando… Yarbis se reabrirá solo.</span>;
  if (state === "error") return <span className="ml-auto text-danger">{error || "No se pudo instalar"}</span>;
  return null;
}

/**
 * Busca actualizaciones al arrancar, cada 30 min, al mostrar la ventana y desde la
 * bandeja. Con la ventana oculta se instala sola (si esta activado); nunca corta una
 * tarea del agente: espera a que el motor este inactivo. Informa al motor de todo para
 * que el movil lo vea y pueda pedir que se instale (evento `app.update.install`).
 */
function DesktopUpdates({ api }: { api: ApiClient }) {
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [state, setState] = useState<InstallState>("idle");
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const updateRef = useRef<UpdateInfo | null>(null);
  updateRef.current = update;
  const stateRef = useRef({ state, error });
  stateRef.current = { state, error };

  const installRef = useRef<() => void>(() => {});
  // La respuesta trae si el movil pidio instalar: asi no se pierde el pedido aunque el
  // evento llegara con el canal de eventos caido (se informa al reconectar y cada 30 min).
  const report = useCallback(
    (found: UpdateInfo | null = updateRef.current, now = stateRef.current) =>
      void api
        .reportAppUpdate({ available: found?.version ?? null, notes: found?.notes ?? null, state: now.state, error: now.error })
        .then((status) => {
          if (status.install_requested && found) installRef.current();
        })
        .catch(() => {}),
    [api],
  );

  // Cada cambio de paso (esperando, instalando, error) se ve tambien en el movil.
  useEffect(() => report(updateRef.current, { state, error }), [report, state, error]);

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
  installRef.current = () => void install();

  const check = useCallback(
    async ({ installIfHidden = true } = {}) => {
      if (busy.current) return report();
      try {
        const found = await invoke<UpdateInfo | null>("check_update", { channel: updateChannel() });
        setUpdate(found);
        report(found);
        if (found && installIfHidden && autoUpdate() && (await windowHidden())) void install();
      } catch {
        // Sin red o sin release: se reintenta en el siguiente ciclo. Se informa igual, para
        // que «Buscar actualizaciones» no se quede esperando.
        report();
      }
    },
    [install, report],
  );

  useEffect(() => {
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    // Con una version pendiente, mirar cada pocos minutos si ya se cerro la ventana.
    const pending = setInterval(async () => {
      if (updateRef.current && autoUpdate() && !busy.current && (await windowHidden())) void install();
    }, 2 * 60 * 1000);
    const onVisibility = () => void check();
    document.addEventListener("visibilitychange", onVisibility);
    // Lo pidio el usuario desde el movil; o el motor se reinicio y no sabe lo que hay.
    const offEngine = api.onEngineEvent((event) => {
      if (event.type === "app.update.install" && updateRef.current) void install();
      // «Buscar actualizaciones» (en los ajustes o desde el movil): sin instalar sola.
      else if (event.type === "app.update.check") void check({ installIfHidden: false });
      else if (event.type === "resync") report();
    });
    let offTray = () => {};
    void import("@tauri-apps/api/event").then(({ listen }) =>
      listen("tray-check-updates", async () => {
        const found = await invoke<UpdateInfo | null>("check_update", { channel: updateChannel() }).catch(() => null);
        setUpdate(found);
        report(found);
        if (found) void install(); // lo pidio el usuario desde la bandeja
      }).then((off) => (offTray = off)),
    );
    return () => {
      clearInterval(timer);
      clearInterval(pending);
      document.removeEventListener("visibilitychange", onVisibility);
      offEngine();
      offTray();
    };
  }, [api, check, install, report]);

  if (!update) return null;
  return (
    <Banner version={update.version}>
      {autoUpdate() && state === "idle" && <span className="text-muted">· se instalará sola cuando la cierres</span>}
      {state === "idle" && (
        <button type="button" className="btn-primary ml-auto" onClick={() => void install()}>
          Actualizar ahora
        </button>
      )}
      <StateLine state={state} error={error} />
    </Banner>
  );
}

/** Estado de actualizacion del escritorio, visto desde el movil; se refresca solo. */
export function useRemoteUpdate(api: ApiClient) {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [requested, setRequested] = useState(false);
  // "sent": pedido en camino; "waiting": el motor ya se lo paso al escritorio.
  const [checking, setChecking] = useState<false | "sent" | "waiting">(false);
  const [checked, setChecked] = useState(false);
  // Lecturas que habia al pedir la busqueda: solo cuenta una posterior (la del informe).
  const before = useRef(0);

  // Cuantas lecturas del estado han llegado: «Buscar» solo acepta las posteriores al pedido.
  const [reads, setReads] = useState(0);
  const readsRef = useRef(0);
  readsRef.current = reads;
  const refresh = useCallback(
    () =>
      void api
        .appUpdate()
        .then((s) => {
          setStatus(s);
          setReads((n) => n + 1);
        })
        .catch(() => {}),
    [api],
  );

  useEffect(() => {
    refresh();
    const onVisibility = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onVisibility);
    const off = api.onEngineEvent((event) => {
      if (event.type === "app.update.changed" || event.type === "resync") refresh();
    });
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      off();
    };
  }, [api, refresh]);

  const install = useCallback(async () => {
    setRequestError(null);
    try {
      setStatus(await api.installAppUpdate());
      setRequested(true);
    } catch (e) {
      setRequestError(e instanceof Error ? e.message : String(e));
    }
  }, [api]);

  // «Buscar actualizaciones»: la busqueda la hace el escritorio y contesta con su informe.
  const check = useCallback(async () => {
    setRequestError(null);
    setChecked(false);
    setChecking("sent");
    try {
      const sent = await api.checkAppUpdate();
      if (!sent.checking) {
        setStatus(sent);
        setChecking(false);
        setChecked(true);
        return;
      }
      // La respuesta puede llegar despues del informe del escritorio: no se guarda (diria
      // "buscando" para siempre); se vuelve a leer el estado y se espera uno nuevo.
      before.current = readsRef.current;
      setChecking("waiting");
      refresh();
    } catch (e) {
      setChecking(false);
      setRequestError(e instanceof Error ? e.message : String(e));
    }
  }, [api]);

  useEffect(() => {
    if (checking !== "waiting") return;
    if (status && reads > before.current && !status.checking) {
      setChecking(false);
      setChecked(true);
      return;
    }
    const timer = setTimeout(() => {
      setChecking(false);
      setRequestError("Tu computadora no contestó. Revisa que Yarbis siga abierto allí.");
    }, 30_000);
    return () => clearTimeout(timer);
  }, [checking, status, reads]);

  // Tambien cuenta un pedido hecho desde otro dispositivo (o antes de recargar).
  return { status, requested: requested || Boolean(status?.install_requested), requestError, install, refresh, check, checking: Boolean(checking), checked };
}

/**
 * En la PWA: la app de escritorio busca e instala; aqui se ve si hay version nueva y se
 * le pide que se actualice. Yarbis se reinicia solo y la PWA se reconecta sola.
 */
function RemoteUpdates({ api }: { api: ApiClient }) {
  const { status, requested, requestError, install } = useRemoteUpdate(api);
  if (!status?.available) return null;
  const state = status.state as InstallState;
  return (
    <Banner version={status.available}>
      {state === "idle" && !requested && status.desktop_connected && (
        <button type="button" className="btn-primary ml-auto" onClick={() => void install()}>
          Actualizar
        </button>
      )}
      {state === "idle" && requested && <span className="ml-auto text-muted">Pedido a tu computadora…</span>}
      {!status.desktop_connected && <span className="ml-auto text-muted">Abre Yarbis en tu computadora para actualizar.</span>}
      {requestError && <span className="ml-auto text-danger">{requestError}</span>}
      <StateLine state={state} error={status.error} />
    </Banner>
  );
}

/** Ajustes → Actualizaciones: version actual, nueva, buscar y actualizar (PC y movil). */
export function RemoteUpdateSection({ api, desktop = false }: { api: ApiClient; desktop?: boolean }) {
  const { status, requested, requestError, install, check, checking, checked } = useRemoteUpdate(api);
  const busy = status?.state === "waiting" || status?.state === "installing";
  return (
    <div className="space-y-2 text-sm">
      <p>
        {desktop ? "Versión instalada" : "Versión instalada en tu computadora"}: <strong>{status?.current ?? "…"}</strong>
      </p>
      {status?.available ? (
        <>
          <p>
            Hay una versión nueva: <strong>{status.available}</strong>
          </p>
          {status.desktop_connected ? (
            <button type="button" className="btn-primary" disabled={requested || status.state !== "idle"} onClick={() => void install()}>
              {status.state === "waiting" ? "Esperando a que termine la tarea…" : status.state === "installing" ? "Instalando…" : requested ? "Pedido a tu computadora…" : "Actualizar Yarbis"}
            </button>
          ) : (
            <p className="text-muted">Abre Yarbis en tu computadora para poder actualizar.</p>
          )}
        </>
      ) : (
        status && <p className="text-muted">{checked ? "Acabo de buscar: tienes la versión más reciente." : "Tienes la versión más reciente."}</p>
      )}
      {status?.desktop_connected && !busy && (
        <button type="button" className="btn" disabled={checking} onClick={() => void check()}>
          <RefreshCw className={`size-4 ${checking ? "animate-spin" : ""}`} /> {checking ? "Buscando…" : "Buscar actualizaciones"}
        </button>
      )}
      {requestError && <p className="text-danger">{requestError}</p>}
      <p className="text-xs text-muted">Te avisamos con una notificación cuando Yarbis ya se haya actualizado.</p>
    </div>
  );
}
