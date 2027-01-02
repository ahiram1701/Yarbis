import { AlarmClock, Play, Plus, Sparkles, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ConversationInfo, FollowupInfo, ScheduledTask, ScheduledTaskStatus, Settings, TelegramStatus } from "../api/types";
import { KIND_SHORT, repeatLabel, whenLabel } from "../lib/followups";
import { toast } from "../lib/toast";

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
  onOpenConversation,
}: {
  api: ApiClient;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
  onOpenConversation?: (id: string) => void;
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
      <FollowupsOverview api={api} settings={settings} update={update} onOpenConversation={onOpenConversation} />
      <h3 className="pt-2 text-sm font-medium">Tareas programadas</h3>
      <p className="text-xs text-muted">
        Yarbis ejecuta estas tareas solo, con el modo proactivo: lee y te avisa; lo demás queda aparcado hasta que lo apruebes (aquí o en
        Telegram). Si el modo por defecto o el de la conversación de la tarea es «Todo permitido», no pregunta.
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
                  title="Cron de 5 campos: minuto hora día mes día-semana"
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
                  {info.next_run ? `Próxima: ${new Date(info.next_run).toLocaleString()}. ` : ""}
                  {info.last_run ? `Última: ${new Date(info.last_run).toLocaleString()}.` : "Aún no se ha ejecutado."}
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
        <Plus className="size-4" /> Añadir tarea
      </button>

      <div className="grid gap-3 sm:grid-cols-3">
        <label className="field">
          <span>Ejecuciones al día</span>
          <input
            type="number"
            min={0}
            className="input"
            aria-label="Ejecuciones al día"
            value={proactive.max_runs_per_day}
            onChange={(e) => update({ proactive: { ...proactive, max_runs_per_day: Number(e.target.value) } })}
          />
        </label>
      </div>

      <p className="text-xs text-muted">Las horas de silencio de los avisos están en Ajustes → Notificaciones.</p>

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

/** Seguimientos activos de todas las conversaciones y sus ajustes. */
function FollowupsOverview({
  api,
  settings,
  update,
  onOpenConversation,
}: {
  api: ApiClient;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
  onOpenConversation?: (id: string) => void;
}) {
  const proactive = settings.proactive;
  const [items, setItems] = useState<FollowupInfo[]>([]);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const load = useCallback(() => {
    api.listFollowups().then(setItems).catch(() => {});
    api
      .listConversations(undefined, true)
      .then((list: ConversationInfo[]) => setTitles(Object.fromEntries(list.map((c) => [c.id, c.title]))))
      .catch(() => {});
  }, [api]);
  useEffect(() => {
    load();
    return api.onEngineEvent((e) => (e.type === "followup.changed" || e.type === "resync") && load());
  }, [api, load]);

  return (
    <div className="space-y-3 rounded-xl border border-border p-3" data-testid="followups-overview">
      <h3 className="flex items-center gap-2 text-sm font-medium">
        <AlarmClock className="size-4 text-accent" /> Seguimientos
      </h3>
      <p className="text-xs text-muted">
        Yarbis vuelve a una conversación cuando toca: te pregunta, revisa algo o sigue trabajando. Créalos con el reloj de la cabecera del chat o
        pidiéndoselo («recuérdame el jueves…»).
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="accent-[var(--color-accent)]"
          checked={proactive.followups_enabled}
          onChange={(e) => update({ proactive: { ...proactive, followups_enabled: e.target.checked } })}
        />
        Activar seguimientos
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1 accent-[var(--color-accent)]"
          disabled={!proactive.followups_enabled}
          checked={proactive.followups_by_yarbis}
          onChange={(e) => update({ proactive: { ...proactive, followups_by_yarbis: e.target.checked } })}
        />
        <span>
          Yarbis puede crearlos por su cuenta
          <span className="block text-xs text-muted">Cuando menciones algo futuro o pendiente. Siempre te lo dice y puedes cancelarlo.</span>
        </span>
      </label>
      {items.length === 0 ? (
        <p className="text-xs text-muted">No hay seguimientos activos.</p>
      ) : (
        <ul className="space-y-1.5" aria-label="Seguimientos activos">
          {items.map((f) => (
            <li key={f.id} className="flex items-center gap-2 rounded-lg border border-border px-2 py-1.5 text-sm" data-testid="followup-row">
              <button
                type="button"
                className="min-w-0 flex-1 text-left"
                title="Abrir la conversación"
                onClick={() => onOpenConversation?.(f.conversation_id)}
              >
                <span className="block truncate">
                  <span className="font-medium">{whenLabel(f.due_at)}</span> · {KIND_SHORT[f.kind]}: {f.instruction}
                </span>
                <span className="block truncate text-xs text-muted">
                  {titles[f.conversation_id] ?? "Conversación"}
                  {repeatLabel(f) && ` · ${repeatLabel(f)}`}
                </span>
              </button>
              {f.created_by === "yarbis" && <Sparkles className="size-3.5 shrink-0 text-muted" aria-label="Lo creó Yarbis" />}
              <button
                type="button"
                className="btn-icon shrink-0"
                aria-label="Cancelar seguimiento"
                onClick={() =>
                  void api
                    .cancelFollowup(f.id)
                    .then(load)
                    .catch(toast.error)
                }
              >
                <X className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
