/** Puente con la app de escritorio (Tauri). Fuera de Tauri (PWA, navegador) no hace nada. */

export interface DesktopPrefs {
  backgroundOnClose: boolean;
  startWithSystem: boolean;
  trayAvailable: boolean;
  /** Atajo global de la ventana rapida ("" = ninguno). */
  quickShortcut?: string;
}

export function isDesktop(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function invoke<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  const { invoke: call } = await import("@tauri-apps/api/core");
  return call<T>(command, args);
}

export const getDesktopPrefs = () => invoke<DesktopPrefs>("get_desktop_prefs");
export const setDesktopPrefs = (prefs: DesktopPrefs) => invoke<DesktopPrefs>("set_desktop_prefs", { prefs });

/** "Nueva conversacion" desde el menu de la bandeja. */
export async function onTrayNewConversation(handler: () => void): Promise<() => void> {
  if (!isDesktop()) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen("tray-new-conversation", handler);
}

/** Icono de la ventana, la barra de tareas y la bandeja (PNG). `null` = el del instalador. */
export async function setAppIcon(png: Uint8Array | null): Promise<void> {
  if (!isDesktop()) return;
  await invoke<void>("set_app_icon", { png: png ? Array.from(png) : null });
}

/** Ventana rapida: seguir la conversacion en la ventana principal. */
export const openInMain = (conversationId: string) => invoke<void>("open_in_main", { conversationId });

export async function hideQuickWindow(): Promise<void> {
  if (!isDesktop()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().hide();
}

/** La ventana rapida pide abrir una conversacion en la principal. */
export async function onOpenConversation(handler: (id: string) => void): Promise<() => void> {
  if (!isDesktop()) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen<string>("open-conversation", (event) => handler(event.payload));
}

/** ¿La ventana principal no se ve? Cerrada (en la bandeja), minimizada o detras de otra app. */
export async function mainWindowHidden(): Promise<boolean> {
  if (!isDesktop()) return false;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  // No basta con «oculta o minimizada»: detras de otras ventanas tampoco la ves. Si no
  // tiene el foco (otra app esta al frente), «Oye Yarbis» contesta en la burbuja.
  return !(await win.isVisible()) || (await win.isMinimized()) || !(await win.isFocused());
}

// Lo que dijiste tras «Yarbis» pasa a la burbuja por localStorage (mismo origen y misma
// carpeta de datos): asi no hay que esperar a que cargue para mandarselo.
const BUBBLE_KEY = "yarbis.bubble.first";

/** «Oye Yarbis» sin la ventana al frente: abre la burbuja flotante. */
export async function showVoiceBubble(first: string): Promise<void> {
  localStorage.setItem(BUBBLE_KEY, first);
  await invoke<void>("show_voice_bubble");
}

/** En la burbuja: lo que dijiste tras el nombre (una sola vez). */
export function takeBubbleFirst(): string {
  const first = localStorage.getItem(BUBBLE_KEY) ?? "";
  localStorage.removeItem(BUBBLE_KEY);
  return first;
}

export const closeVoiceBubble = () => invoke<void>("close_voice_bubble");

/** La burbuja se cerro: la ventana principal vuelve a esperar su nombre. */
export async function onVoiceBubbleClosed(handler: () => void): Promise<() => void> {
  if (!isDesktop()) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen("voice-bubble-closed", handler);
}
