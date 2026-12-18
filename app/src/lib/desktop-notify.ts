import type { ApiClient } from "../api/client";
import { isDesktop } from "./desktop";
import { isAttending } from "./presence";

/**
 * Avisos nativos del sistema en la app de escritorio (Windows, macOS, Linux).
 *
 * El motor crea el aviso solo si nadie mira esa conversacion; aqui se muestra como
 * notificacion del sistema si la ventana no esta delante (oculta en la bandeja, minimizada
 * o detras de otra). En el movil se encarga el push de la PWA (lib/push.ts).
 */

/** Ventana en la que volver a Yarbis tras un aviso abre su conversacion. */
export const OPEN_ON_RETURN_MS = 2 * 60_000;

async function plugin() {
  return import("@tauri-apps/plugin-notification");
}

export async function desktopNotificationsAllowed(request = false): Promise<boolean> {
  if (!isDesktop()) return false;
  const { isPermissionGranted, requestPermission } = await plugin();
  if (await isPermissionGranted()) return true;
  return request ? (await requestPermission()) === "granted" : false;
}

export async function showDesktopNotification(title: string, body: string): Promise<boolean> {
  if (!(await desktopNotificationsAllowed(true))) return false;
  const { sendNotification } = await plugin();
  sendNotification({ title, body: body.length > 300 ? `${body.slice(0, 299)}…` : body });
  return true;
}

/**
 * Escucha los avisos del motor y los muestra como notificaciones nativas. Al volver a la
 * ventana poco despues de un aviso, abre su conversacion (en el escritorio el clic en la
 * notificacion solo trae la app al frente; no dice cual se pulso).
 */
export function startDesktopNotifications(api: ApiClient, open: (conversationId: string) => void): () => void {
  if (!isDesktop()) return () => {};
  const shown = new Set<number>();
  let pending: { conversationId: string; at: number } | null = null;

  const off = api.onEngineEvent((event) => {
    if (event.type !== "notification.created" || event.notification_id == null || isAttending()) return;
    const id = event.notification_id;
    if (shown.has(id)) return;
    shown.add(id);
    void api
      .listNotifications()
      .then(async (items) => {
        const info = items.find((n) => n.id === id);
        // Las versiones nuevas ya las anuncia el banner de la propia app.
        if (!info || info.read || info.kind === "update") return;
        if (await showDesktopNotification(info.title, info.body)) {
          if (info.conversation_id) pending = { conversationId: info.conversation_id, at: Date.now() };
        }
      })
      .catch(() => {});
  });

  const onFocus = () => {
    if (pending && Date.now() - pending.at < OPEN_ON_RETURN_MS) open(pending.conversationId);
    pending = null;
  };
  window.addEventListener("focus", onFocus);
  return () => {
    off();
    window.removeEventListener("focus", onFocus);
  };
}
