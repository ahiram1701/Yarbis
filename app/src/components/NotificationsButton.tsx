import { Bell, BellOff, BellRing, Check, CircleAlert, Clock, MessageSquareText, ShieldQuestion, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { NotificationInfo } from "../api/types";
import { dateGroup, relativeTime } from "../lib/dates";
import { disablePush, enablePush, onPushOpen, pushState, testPush, type PushState } from "../lib/push";
import { toast } from "../lib/toast";

function KindIcon({ n }: { n: NotificationInfo }) {
  if (n.kind === "approval") return <ShieldQuestion className="mt-0.5 size-4 shrink-0 text-warn" />;
  if (n.kind === "reply") return <MessageSquareText className="mt-0.5 size-4 shrink-0 text-accent" />;
  if (n.title.startsWith("Fallo")) return <CircleAlert className="mt-0.5 size-4 shrink-0 text-danger" />;
  return <Clock className="mt-0.5 size-4 shrink-0 text-muted" />;
}

/** Campana con los avisos: respuestas, permisos pendientes y tareas programadas. */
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
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  useEffect(() => onPushOpen(onOpen), [onOpen]);

  const unread = items.filter((n) => !n.read).length;
  const groups = useMemo(() => {
    const out: { group: string; items: NotificationInfo[] }[] = [];
    for (const n of items) {
      const group = dateGroup(n.created_at);
      const last = out[out.length - 1];
      if (last?.group === group) last.items.push(n);
      else out.push({ group, items: [n] });
    }
    return out;
  }, [items]);

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        aria-label={unread ? `Notificaciones (${unread} sin leer)` : "Notificaciones"}
        aria-expanded={open}
        title="Avisos"
        className="btn-icon relative"
        onClick={() => {
          setOpen(!open);
          if (!open) load();
        }}
      >
        {unread ? <BellRing className="size-5" /> : <Bell className="size-5" />}
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-semibold text-on-accent">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div
          className="toast-in fixed left-2 right-2 top-12 z-50 overflow-hidden rounded-xl border border-border shadow-xl [background:linear-gradient(var(--color-panel),var(--color-panel)),var(--color-bg)] md:absolute md:left-0 md:right-auto md:top-9 md:w-96"
          role="dialog"
          aria-label="Avisos"
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-3 py-2 text-sm">
            <span className="font-medium">Avisos</span>
            <span className="flex items-center gap-3 text-xs text-muted">
              {unread > 0 && (
                <button type="button" className="flex items-center gap-1 hover:text-fg" onClick={() => void api.readNotifications().then(load)}>
                  <Check className="size-3" /> Marcar leídos
                </button>
              )}
              {items.length > 0 && (
                <button
                  type="button"
                  className="flex items-center gap-1 hover:text-danger"
                  onClick={() => void api.clearNotifications().then(load).catch(toast.error)}
                >
                  <Trash2 className="size-3" /> Borrar todos
                </button>
              )}
            </span>
          </div>
          <div className="max-h-[min(28rem,70vh)] overflow-y-auto">
            {items.length === 0 && (
              <div className="flex flex-col items-center gap-2 px-3 py-8 text-center text-sm text-muted">
                <BellOff className="size-6 opacity-60" />
                Sin avisos. Te avisaré cuando una respuesta termine o necesite tu permiso mientras no la estés mirando.
              </div>
            )}
            {groups.map(({ group, items: list }) => (
              <section key={group} aria-label={group}>
                <h3 className="sticky top-0 bg-panel px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-muted">{group}</h3>
                <ul>
                  {list.map((n) => (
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
                        <KindIcon n={n} />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-baseline gap-2">
                            <span className={`min-w-0 flex-1 truncate ${n.read ? "" : "font-medium"}`}>{n.title}</span>
                            <span className="shrink-0 text-[11px] text-muted">{relativeTime(n.created_at)}</span>
                          </span>
                          <span className="line-clamp-2 text-xs text-muted">{n.body}</span>
                        </span>
                        {!n.read && <span aria-label="Sin leer" className="mt-1.5 size-2 shrink-0 rounded-full bg-accent" />}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
          <PushToggle api={api} />
        </div>
      )}
    </div>
  );
}

/**
 * Avisos en este dispositivo con la app cerrada (solo en la PWA del movil). Con `always`,
 * explica tambien por que no se puede (Ajustes → Notificaciones).
 */
export function PushToggle({ api, always = false }: { api: ApiClient; always?: boolean }) {
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    void pushState().then(setState);
  }, []);
  if (state === null) return null;
  if (state === "unsupported")
    return always ? (
      <p className="text-xs text-muted">
        Este navegador no admite avisos con la app cerrada. En el móvil, abre Yarbis por HTTPS como app instalada (Ajustes → Móvil).
      </p>
    ) : null;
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
    <div className={`space-y-1 text-xs ${always ? "" : "border-t border-border px-3 py-2"}`} data-testid="push-toggle">
      {state === "install-first" && <p className="text-muted">Para recibir avisos en el iPhone, añade Yarbis a la pantalla de inicio y ábrelo desde ahí.</p>}
      {state === "denied" && <p className="text-muted">Los avisos están bloqueados. Actívalos para Yarbis en los ajustes del navegador o del teléfono.</p>}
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
