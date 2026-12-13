import { Bell, BellRing, Check, Clock, ShieldQuestion } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { NotificationInfo } from "../api/types";
import { disablePush, enablePush, onPushOpen, pushState, testPush, type PushState } from "../lib/push";

/** Campana con los avisos de tareas programadas y acciones aparcadas. */
export function NotificationsButton({ api, onOpen }: { api: ApiClient; onOpen: (conversationId: string) => void }) {
  const [items, setItems] = useState<NotificationInfo[]>([]);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    api.listNotifications().then(setItems).catch(() => {});
  }, [api]);

  useEffect(() => {
    load();
    const off = api.onEngineEvent((event) => {
      if (event.type.startsWith("notification.") || event.type === "resync") load();
    });
    const timer = setInterval(load, 60_000); // respaldo si el canal de eventos cae
    return () => {
      off();
      clearInterval(timer);
    };
  }, [api, load]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  useEffect(() => onPushOpen(onOpen), [onOpen]);

  const unread = items.filter((n) => !n.read).length;

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        aria-label={unread ? `Notificaciones (${unread} sin leer)` : "Notificaciones"}
        className="btn-icon relative"
        onClick={() => {
          setOpen(!open);
          if (!open) load();
        }}
      >
        <Bell className="size-5" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 grid size-4 place-items-center rounded-full bg-accent text-[10px] text-on-accent">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="fixed left-2 right-2 top-12 z-50 rounded-lg md:absolute md:left-0 md:right-auto md:top-9 md:w-80 border border-border bg-panel shadow-lg" role="dialog" aria-label="Avisos">
          <div className="flex items-center justify-between border-b border-border px-3 py-2 text-sm">
            <span className="font-medium">Avisos</span>
            {unread > 0 && (
              <button type="button" className="flex items-center gap-1 text-xs text-muted hover:text-fg" onClick={() => void api.readNotifications().then(load)}>
                <Check className="size-3" /> Marcar leidos
              </button>
            )}
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {items.length === 0 && <li className="px-3 py-4 text-sm text-muted">Sin avisos.</li>}
            {items.map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  className={`flex w-full gap-2 px-3 py-2 text-left text-sm hover:bg-hover ${n.read ? "text-muted" : ""}`}
                  onClick={() => {
                    void api.readNotifications([n.id]).then(load);
                    if (n.conversation_id) onOpen(n.conversation_id);
                    setOpen(false);
                  }}
                >
                  {n.kind === "approval" ? <ShieldQuestion className="mt-0.5 size-4 shrink-0 text-accent" /> : <Clock className="mt-0.5 size-4 shrink-0" />}
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{n.title}</span>
                    <span className="line-clamp-2 text-xs">{n.body}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <PushToggle api={api} />
        </div>
      )}
    </div>
  );
}

/** Avisos en este dispositivo con la app cerrada (solo en la PWA del movil). */
function PushToggle({ api }: { api: ApiClient }) {
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    void pushState().then(setState);
  }, []);
  if (state === null || state === "unsupported") return null;
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setNote(null);
    try {
      await action();
    } catch (e) {
      setNote(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-1 border-t border-border px-3 py-2 text-xs" data-testid="push-toggle">
      {state === "install-first" && <p className="text-muted">Para recibir avisos en el iPhone, añade Yarbis a la pantalla de inicio y ábrelo desde ahí.</p>}
      {state === "denied" && <p className="text-muted">Los avisos están bloqueados. Actívalos en los ajustes del teléfono para Yarbis.</p>}
      {state === "off" && (
        <button
          type="button"
          className="flex items-center gap-1 font-medium text-accent hover:underline"
          disabled={busy}
          onClick={() => void run(async () => setState(await enablePush(api)))}
        >
          <BellRing className="size-3.5" /> Activar avisos en este dispositivo
        </button>
      )}
      {state === "on" && (
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1 text-muted">
            <BellRing className="size-3.5 text-accent" /> Avisos activados aquí
          </span>
          <span className="flex gap-3">
            <button type="button" className="hover:underline" disabled={busy} onClick={() => void run(() => testPush(api).then(() => setNote("Enviado. Debería llegarte en unos segundos.")))}>
              Probar
            </button>
            <button
              type="button"
              className="text-danger hover:underline"
              disabled={busy}
              onClick={() => void run(() => disablePush(api).then(() => setState("off")))}
            >
              Desactivar
            </button>
          </span>
        </div>
      )}
      {note && <p className="text-muted">{note}</p>}
    </div>
  );
}
