import type { ApiClient } from "../api/client";

/**
 * Presencia: le dice al motor que conversacion tiene delante el usuario en esta ventana.
 *
 * El motor solo avisa (escritorio, movil) de respuestas y permisos de conversaciones que
 * nadie esta mirando; si estas delante ya lo ves en pantalla. Si el latido deja de llegar
 * (ventana cerrada, movil bloqueado) el motor lo da por ausente a los ~75 s.
 */

export const HEARTBEAT_MS = 30_000;

let id: string | null = null;
/** Un id por ventana (sessionStorage es por pestaña y sobrevive a recargar). */
export function clientId(): string {
  if (id) return id;
  try {
    id = sessionStorage.getItem("yarbis.client-id");
    if (!id) {
      id = crypto.randomUUID();
      sessionStorage.setItem("yarbis.client-id", id);
    }
  } catch {
    id = Math.random().toString(36).slice(2) + Date.now().toString(36);
  }
  return id;
}

/** El usuario tiene esta ventana delante: visible y con el foco. */
export function isAttending(): boolean {
  return document.visibilityState === "visible" && document.hasFocus();
}

export interface PresenceHandle {
  setConversation(conversationId: string | null): void;
  stop(): void;
}

export function startPresence(api: ApiClient, initial: string | null): PresenceHandle {
  let conversation = initial;
  let last = "";
  let timer: ReturnType<typeof setInterval> | undefined;

  const send = (force = false) => {
    const visible = isAttending();
    const key = `${visible}|${conversation ?? ""}`;
    // Sin cambios, solo el latido periodico (force) repite el aviso.
    if (!force && key === last) return;
    if (!visible && last.startsWith("false")) return;
    last = key;
    void api.presence(clientId(), conversation, visible).catch(() => {});
  };
  const onChange = () => send();
  // Al cerrar o salir de la app la pagina aun puede decirse «visible»: se avisa la salida igual.
  const onLeave = () => {
    if (last.startsWith("false")) return;
    last = `false|${conversation ?? ""}`;
    void api.presence(clientId(), conversation, false).catch(() => {});
  };

  document.addEventListener("visibilitychange", onChange);
  window.addEventListener("focus", onChange);
  window.addEventListener("blur", onChange);
  // iOS a veces no dispara visibilitychange al cerrar o cambiar de app; pagehide si.
  window.addEventListener("pagehide", onLeave);
  timer = setInterval(() => isAttending() && send(true), HEARTBEAT_MS);
  send(true);

  return {
    setConversation(next) {
      conversation = next;
      send();
    },
    stop() {
      clearInterval(timer);
      timer = undefined;
      document.removeEventListener("visibilitychange", onChange);
      window.removeEventListener("focus", onChange);
      window.removeEventListener("blur", onChange);
      window.removeEventListener("pagehide", onLeave);
      void api.presence(clientId(), null, false).catch(() => {});
    },
  };
}
