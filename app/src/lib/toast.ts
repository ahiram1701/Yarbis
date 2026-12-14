/** Avisos breves en pantalla (toasts) sin bloquear: errores, confirmaciones y "deshacer". */

export type ToastKind = "info" | "success" | "error";

export interface Toast {
  id: number;
  kind: ToastKind;
  text: string;
  action?: { label: string; run: () => void };
}

type Listener = (toasts: Toast[]) => void;

let toasts: Toast[] = [];
let next = 1;
const listeners = new Set<Listener>();
const timers = new Map<number, ReturnType<typeof setTimeout>>();

function publish() {
  for (const listener of listeners) listener(toasts);
}

export function dismissToast(id: number) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  toasts = toasts.filter((t) => t.id !== id);
  publish();
}

export function toast(text: string, options: { kind?: ToastKind; action?: Toast["action"]; ms?: number } = {}): number {
  const kind = options.kind ?? "info";
  // El mismo texto repetido (p. ej. un error en bucle) no se apila.
  const same = toasts.find((t) => t.text === text && t.kind === kind);
  if (same) dismissToast(same.id);
  const id = next++;
  toasts = [...toasts.slice(-3), { id, kind, text, action: options.action }];
  const ms = options.ms ?? (kind === "error" ? 8000 : 4000);
  if (ms > 0) timers.set(id, setTimeout(() => dismissToast(id), ms));
  publish();
  return id;
}

toast.error = (error: unknown) =>
  toast(error instanceof Error ? error.message : String(error), { kind: "error" });
toast.success = (text: string, action?: Toast["action"]) => toast(text, { kind: "success", action });

export function onToasts(listener: Listener): () => void {
  listeners.add(listener);
  listener(toasts);
  return () => listeners.delete(listener);
}
