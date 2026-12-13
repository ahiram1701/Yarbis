import type { ApiClient } from "../api/client";

/** Avisos push de la PWA (con la app cerrada). En el escritorio no hacen falta. */

const isTauri = () => "__TAURI_INTERNALS__" in window;
const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const standalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;

export type PushState = "unsupported" | "install-first" | "denied" | "off" | "on";

export function pushSupported(): boolean {
  return (
    !isTauri() &&
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

async function currentSubscription(): Promise<PushSubscription | null> {
  const registration = await navigator.serviceWorker.getRegistration();
  return (await registration?.pushManager.getSubscription()) ?? null;
}

export async function pushState(): Promise<PushState> {
  // En iPhone solo la app añadida a la pantalla de inicio puede recibir avisos.
  if (isIos() && !standalone() && !isTauri()) return "install-first";
  if (!pushSupported()) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  if (Notification.permission !== "granted") return "off";
  return (await currentSubscription()) ? "on" : "off";
}

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const raw = atob(base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4));
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

/** Pide permiso (debe llamarse desde un toque del usuario) y registra este dispositivo. */
export async function enablePush(api: ApiClient): Promise<PushState> {
  // Primero el permiso: iOS solo lo pide si viene directo de un toque.
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "denied" : "off";
  const registration = await navigator.serviceWorker.ready;
  const { public_key } = await api.pushInfo();
  let subscription = await registration.pushManager.getSubscription();
  if (subscription) {
    // Si cambio la clave del motor, la suscripcion vieja ya no sirve.
    const current = subscription.options.applicationServerKey;
    const same = current && btoa(String.fromCharCode(...new Uint8Array(current))).replace(/=+$/, "") ===
      btoa(String.fromCharCode(...keyBytes(public_key))).replace(/=+$/, "");
    if (!same) {
      await subscription.unsubscribe();
      subscription = null;
    }
  }
  subscription ??= await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) });
  const json = subscription.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } };
  await api.pushSubscribe(json);
  return "on";
}

export async function disablePush(api: ApiClient): Promise<void> {
  const subscription = await currentSubscription();
  if (!subscription) return;
  await api.pushUnsubscribe(subscription.endpoint).catch(() => {});
  await subscription.unsubscribe();
}

export async function testPush(api: ApiClient): Promise<void> {
  const subscription = await currentSubscription();
  if (subscription) await api.pushTest(subscription.endpoint);
}

/** Tocar un aviso abre su conversacion (por mensaje del service worker o por ?c=). */
export function onPushOpen(open: (conversationId: string) => void): () => void {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("c");
  if (fromUrl) {
    open(fromUrl);
    params.delete("c");
    const query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? `?${query}` : "") + window.location.hash);
  }
  if (!("serviceWorker" in navigator)) return () => {};
  const listener = (event: MessageEvent<{ type?: string; conversation_id?: string }>) => {
    if (event.data?.type === "yarbis-open" && event.data.conversation_id) open(event.data.conversation_id);
  };
  navigator.serviceWorker.addEventListener("message", listener);
  return () => navigator.serviceWorker.removeEventListener("message", listener);
}
