/**
 * Giroscopio para el paralaje del Holograma. Safari de iPhone solo entrega los eventos de
 * orientacion despues de pedir permiso desde un toque del usuario; Android y escritorio no
 * lo piden.
 */
type PermissionApi = { requestPermission?: () => Promise<"granted" | "denied"> };

export function motionNeedsPermission(): boolean {
  if (typeof window === "undefined" || typeof DeviceOrientationEvent === "undefined") return false;
  const api = DeviceOrientationEvent as unknown as PermissionApi;
  return typeof api.requestPermission === "function" && localStorage.getItem(GRANTED) !== "1";
}

const GRANTED = "yarbis.motion-granted";

export async function requestMotionPermission(): Promise<boolean> {
  const api = DeviceOrientationEvent as unknown as PermissionApi;
  if (typeof api.requestPermission !== "function") return true;
  try {
    const ok = (await api.requestPermission()) === "granted";
    if (ok) localStorage.setItem(GRANTED, "1");
    return ok;
  } catch {
    return false;
  }
}

/** Inclinacion suavizada en -1..1 (x: izquierda/derecha, y: adelante/atras). */
export function onTilt(listener: (x: number, y: number) => void): () => void {
  if (typeof window === "undefined" || typeof DeviceOrientationEvent === "undefined") return () => {};
  let base: { beta: number; gamma: number } | null = null;
  const onOrientation = (e: DeviceOrientationEvent) => {
    if (e.beta === null || e.gamma === null) return;
    // La primera lectura es la postura "neutra" (como sostienes el celular).
    base ??= { beta: e.beta, gamma: e.gamma };
    const clamp = (v: number) => Math.max(-1, Math.min(1, v));
    listener(clamp((e.gamma - base.gamma) / 25), clamp((e.beta - base.beta) / 25));
  };
  window.addEventListener("deviceorientation", onOrientation);
  return () => window.removeEventListener("deviceorientation", onOrientation);
}
