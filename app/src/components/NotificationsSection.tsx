import { BellRing, Monitor, Smartphone } from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { Settings } from "../api/types";
import { isDesktop } from "../lib/desktop";
import { desktopNotificationsAllowed, showDesktopNotification } from "../lib/desktop-notify";
import { toast } from "../lib/toast";
import { PushToggle } from "./NotificationsButton";

/** Ajustes → Notificaciones: cuándo avisar y en qué dispositivos. */
export function NotificationsSection({
  api,
  settings,
  update,
}: {
  api: ApiClient;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
}) {
  const proactive = settings.proactive;
  const desktop = isDesktop();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  useEffect(() => {
    if (desktop) void desktopNotificationsAllowed().then(setAllowed).catch(() => setAllowed(false));
  }, [desktop]);

  return (
    <section className="space-y-4">
      <h2 className="section-title">Notificaciones</h2>
      <p className="text-sm text-muted">
        Yarbis te avisa cuando una respuesta termina o necesita tu permiso <strong>en una conversación que no estás mirando</strong>{" "}
        (ventana oculta o en otra conversación), y siempre de las tareas programadas.
      </p>

      <label className="flex items-start gap-3 rounded-xl border border-border p-3">
        <input
          type="checkbox"
          className="mt-1 accent-[var(--color-accent)]"
          checked={proactive.notify_app_runs}
          onChange={(e) => update({ proactive: { ...proactive, notify_app_runs: e.target.checked } })}
        />
        <span>
          <span className="block text-sm font-medium">Avisar de mis conversaciones</span>
          <span className="block text-xs text-muted">Respuestas terminadas y permisos pendientes. Si lo apagas, solo avisa de las tareas programadas.</span>
        </span>
      </label>

      <div className="space-y-2 rounded-xl border border-border p-3">
        <h3 className="text-sm font-medium">Horas de silencio</h3>
        <p className="text-xs text-muted">Los avisos siguen llegando, pero sin sonido.</p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="field">
            <span>Desde</span>
            <input
              type="time"
              className="input"
              aria-label="Silencio desde"
              value={proactive.quiet_start}
              onChange={(e) => update({ proactive: { ...proactive, quiet_start: e.target.value } })}
            />
          </label>
          <label className="field">
            <span>Hasta</span>
            <input
              type="time"
              className="input"
              aria-label="Silencio hasta"
              value={proactive.quiet_end}
              onChange={(e) => update({ proactive: { ...proactive, quiet_end: e.target.value } })}
            />
          </label>
          {(proactive.quiet_start || proactive.quiet_end) && (
            <button type="button" className="btn py-2 text-xs" onClick={() => update({ proactive: { ...proactive, quiet_start: "", quiet_end: "" } })}>
              Quitar
            </button>
          )}
        </div>
      </div>

      {desktop && (
        <div className="space-y-2 rounded-xl border border-border p-3" data-testid="desktop-notifications">
          <h3 className="flex items-center gap-2 text-sm font-medium">
            <Monitor className="size-4" /> Este ordenador
          </h3>
          <p className="text-xs text-muted">
            {allowed === false
              ? "El sistema tiene bloqueadas las notificaciones de Yarbis. Actívalas en la configuración de notificaciones del sistema."
              : "Notificaciones del sistema mientras Yarbis está abierto o en la bandeja. Al volver a la ventana se abre la conversación del aviso."}
          </p>
          <button
            type="button"
            className="btn flex items-center gap-1 text-xs"
            onClick={() =>
              void showDesktopNotification("Yarbis", "Así se verán los avisos en este ordenador.")
                .then((ok) => {
                  setAllowed(ok);
                  if (!ok) toast("El sistema no permite notificaciones de Yarbis.", { kind: "error" });
                })
                .catch(toast.error)
            }
          >
            <BellRing className="size-3.5" /> Enviar aviso de prueba
          </button>
        </div>
      )}

      {!desktop && (
        <div className="space-y-1 rounded-xl border border-border p-3">
          <h3 className="flex items-center gap-2 text-sm font-medium">
            <Smartphone className="size-4" /> Este dispositivo
          </h3>
          <PushToggle api={api} always />
        </div>
      )}
    </section>
  );
}
