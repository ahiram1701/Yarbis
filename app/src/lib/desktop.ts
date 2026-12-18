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
