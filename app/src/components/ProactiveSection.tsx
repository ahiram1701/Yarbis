import { Play, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ScheduledTask, ScheduledTaskStatus, Settings, TelegramStatus } from "../api/types";

function slug(name: string): string {
  const base = name
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 30);
  return `${base || "tarea"}-${Math.random().toString(36).slice(2, 6)}`;
}

/** Tareas programadas, horas de silencio, presupuesto y Telegram. Se guarda con "Guardar". */
export function ProactiveSection({
  api,
  settings,
  update,
}: {
  api: ApiClient;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
}) {
  const proactive = settings.proactive;
  const [status, setStatus] = useState<Record<string, ScheduledTaskStatus>>({});
  const [telegram, setTelegram] = useState<TelegramStatus | null>(null);
  const [pairing, setPairing] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api
      .proactiveStatus()
      .then((list) => setStatus(Object.fromEntries(list.map((s) => [s.id, s]))))
      .catch(() => {});
    api.telegramStatus().then(setTelegram).catch(() => {});
  }, [api]);

  useEffect(refresh, [refresh]);

  const setTasks = (tasks: ScheduledTask[]) => update({ proactive: { ...proactive, tasks } });
  const editTask = (index: number, patch: Partial<ScheduledTask>) =>
    setTasks(proactive.tasks.map((t, i) => (i === index ? { ...t, ...patch } : t)));

  const runNow = async (id: string) => {
    try {
      await api.runTask(id);
      setMessage("Tarea lanzada: veras el resultado en las notificaciones.");
    } catch (e) {
      setMessage(String(e));
    }
  };

  const pair = async () => {
    try {
      const { code } = await api.telegramPairing();
      setPairing(code);
    } catch (e) {
      setMessage(String(e));
    }
  };

  return (
    <section className="space-y-4">
      <h2 className="section-title">Proactivo</h2>
      <p className="text-xs text-muted">
        Yarbis ejecuta estas tareas solo, con el modo proactivo: lee y te avisa; lo demas queda aparcado hasta que lo apruebes (aqui o en
        Telegram).
      </p>
      <ul className="space-y-3" aria-label="Tareas programadas">
        {proactive.tasks.map((task, index) => {
          const info = status[task.id];
          return (
            <li key={task.id} className="space-y-2 rounded-lg border border-border p-3">
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  aria-label={`Activar ${task.name}`}
                  checked={task.enabled}
                  onChange={(e) => editTask(index, { enabled: e.target.checked })}
                />
                <input
                  className="input flex-1"
                  aria-label="Nombre de la tarea"
                  value={task.name}
                  onChange={(e) => editTask(index, { name: e.target.value })}
                />
                <input
                  className="input w-36 font-mono text-xs"
                  aria-label="Horario cron"
                  title="Cron de 5 campos: minuto hora dia mes dia-semana"
                  value={task.schedule}
                  onChange={(e) => editTask(index, { schedule: e.target.value })}
                />
                <button type="button" aria-label={`Ejecutar ${task.name} ahora`} className="btn-icon" onClick={() => void runNow(task.id)}>
                  <Play className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label={`Borrar ${task.name}`}
                  className="btn-icon hover:text-danger"
                  onClick={() => setTasks(proactive.tasks.filter((_, i) => i !== index))}
                >
                  <Trash2 className="size-4" />
                </button>
              </div>
              <textarea
                className="input"
                rows={2}
                aria-label="Instrucciones de la tarea"
                value={task.prompt}
                onChange={(e) => editTask(index, { prompt: e.target.value })}
              />
              {info && (
                <p className="text-xs text-muted">
                  {info.valid ? "" : "Horario no valido. "}
                  {info.next_run ? `Proxima: ${new Date(info.next_run).toLocaleString()}. ` : ""}
                  {info.last_run ? `Ultima: ${new Date(info.last_run).toLocaleString()}.` : "Aun no se ha ejecutado."}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      <button
        type="button"
        className="btn flex items-center gap-2"
        onClick={() =>
          setTasks([
            ...proactive.tasks,
            { id: slug("tarea"), name: "Nueva tarea", prompt: "Revisa mis notas y dime que tengo pendiente hoy.", schedule: "0 8 * * 1-5", enabled: true },
          ])
        }
      >
        <Plus className="size-4" /> Anadir tarea
      </button>

      <div className="grid grid-cols-3 gap-3">
        <label className="field">
          <span>Silencio desde</span>
          <input
            type="time"
            className="input"
            aria-label="Silencio desde"
            value={proactive.quiet_start}
            onChange={(e) => update({ proactive: { ...proactive, quiet_start: e.target.value } })}
          />
        </label>
        <label className="field">
          <span>hasta</span>
          <input
            type="time"
            className="input"
            aria-label="Silencio hasta"
            value={proactive.quiet_end}
            onChange={(e) => update({ proactive: { ...proactive, quiet_end: e.target.value } })}
          />
        </label>
        <label className="field">
          <span>Ejecuciones al dia</span>
          <input
            type="number"
            min={0}
            className="input"
            aria-label="Ejecuciones al dia"
            value={proactive.max_runs_per_day}
            onChange={(e) => update({ proactive: { ...proactive, max_runs_per_day: Number(e.target.value) } })}
          />
        </label>
      </div>

      <h2 className="section-title pt-2">Telegram</h2>
      <p className="text-xs text-muted">
        Crea un bot con @BotFather, guarda su token en Secretos (telegram-bot-token), activa Telegram y empareja tu chat.
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label="Activar Telegram"
          checked={settings.telegram.enabled}
          onChange={(e) => update({ telegram: { ...settings.telegram, enabled: e.target.checked } })}
        />
        Activar Telegram
      </label>
      {telegram && (
        <div className="flex flex-wrap items-center gap-3 text-sm" data-testid="telegram-status">
          <span className="text-muted">
            {!telegram.token_set ? "Falta el token del bot." : telegram.running ? "Conectado." : "Desconectado (guarda los ajustes)."}{" "}
            {telegram.paired ? "Chat emparejado." : "Sin emparejar."}
          </span>
          {telegram.running && (
            <button type="button" className="btn" onClick={() => void pair()}>
              Emparejar chat
            </button>
          )}
          {telegram.paired && (
            <button type="button" className="text-danger hover:underline" onClick={() => void api.telegramUnpair().then(refresh)}>
              Desemparejar
            </button>
          )}
        </div>
      )}
      {pairing && (
        <p className="rounded-lg bg-hover p-3 text-sm">
          Envia a tu bot: <code className="font-mono font-semibold">/start {pairing}</code> (caduca en 10 minutos)
        </p>
      )}
      {message && <p className="text-sm text-muted">{message}</p>}
    </section>
  );
}
