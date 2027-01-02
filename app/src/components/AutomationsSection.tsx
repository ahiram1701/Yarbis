import { History, MessageSquareText, Pause, Pencil, Play, Plus, Sparkles, Trash2, Zap } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { AutomationEventInfo, AutomationInfo, AutomationSecret, AutomationSpec, AutomationsStatus, Settings } from "../api/types";
import { EVENT_LABEL, newSpec, newTrigger, specOf, STATUS_LABEL, TRIGGERS, triggerKind, type TriggerKind } from "../lib/automations";
import { whenLabel } from "../lib/followups";
import { toast } from "../lib/toast";
import { activateRule, AutomationSummary, SecretBox } from "./AutomationCard";

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Reglas «si pasa esto, avísame». Cada regla se guarda al momento; los limites, con «Guardar». */
export function AutomationsSection({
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
  const [rules, setRules] = useState<AutomationInfo[] | null>(null);
  const [status, setStatus] = useState<AutomationsStatus | null>(null);
  const [editing, setEditing] = useState<{ id: string | null; spec: AutomationSpec } | null>(null);
  const [secret, setSecret] = useState<{ id: string; value: AutomationSecret } | null>(null);
  const config = settings.automations;

  const load = useCallback(() => {
    api.listAutomations().then(setRules).catch((e: unknown) => toast.error(message(e)));
    api.automationsStatus().then(setStatus).catch(() => {});
  }, [api]);
  useEffect(() => {
    load();
    return api.onEngineEvent((e) => ["automation.changed", "settings.updated", "resync"].includes(e.type) && load());
  }, [api, load]);

  const act = async (work: () => Promise<unknown>, done?: string) => {
    try {
      await work();
      if (done) toast.success(done);
    } catch (e) {
      toast.error(message(e));
    }
    load();
  };
  const activate = (rule: AutomationInfo) =>
    act(async () => {
      const value = await activateRule(api, rule);
      if (value) setSecret({ id: rule.id, value });
    }, `«${rule.name}» está activa.`);

  return (
    <section className="space-y-4">
      <h2 className="section-title">Automatizaciones</h2>
      <p className="text-xs text-muted">
        Cuando pase algo, Yarbis lo lee y te avisa, también con la ventana cerrada. Pídeselas en el chat («avísame si baja de precio…») o créalas
        aquí. Solo leen y avisan: no escriben ni envían nada.
      </p>
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="accent-[var(--color-accent)]"
            checked={config.enabled}
            onChange={(e) => update({ automations: { ...config, enabled: e.target.checked } })}
          />
          Automatizaciones en marcha
        </label>
        <label className="field w-44">
          <span>Ejecuciones por hora y regla</span>
          <input
            type="number"
            min={1}
            max={60}
            className="input"
            value={config.max_per_hour}
            onChange={(e) => update({ automations: { ...config, max_per_hour: Number(e.target.value) } })}
          />
        </label>
        <label className="field w-44">
          <span>Puerto de los webhooks</span>
          <input
            type="number"
            min={1024}
            max={65535}
            className="input"
            value={config.hook_port}
            onChange={(e) => update({ automations: { ...config, hook_port: Number(e.target.value) } })}
          />
        </label>
      </div>
      <p className="text-xs text-muted">El límite diario se comparte con las tareas y los seguimientos: está en Proactivo y Telegram.</p>
      {status?.hook_error && <p className="text-sm text-danger">Webhooks: {status.hook_error}</p>}

      {rules?.length === 0 && !editing && <p className="text-sm text-muted">Aún no hay automatizaciones.</p>}
      <ul className="space-y-3" aria-label="Automatizaciones">
        {rules?.map((rule) =>
          editing?.id === rule.id ? (
            <li key={rule.id}>
              <RuleForm api={api} status={status} initial={editing.spec} id={rule.id} onClose={() => setEditing(null)} onSaved={load} />
            </li>
          ) : (
            <li key={rule.id} className="space-y-2 rounded-lg border border-border p-3" data-testid="automation-row">
              <div className="flex items-center gap-2 text-sm">
                <Zap className={`size-4 shrink-0 ${rule.status === "active" ? "text-accent" : "text-muted"}`} />
                <span className="min-w-0 truncate font-medium">{rule.name}</span>
                {rule.created_by === "yarbis" && <Sparkles className="size-3.5 shrink-0 text-muted" aria-label="La propuso Yarbis" />}
                <span className={`ml-auto shrink-0 text-xs ${rule.status === "proposed" ? "text-warn" : "text-muted"}`}>{STATUS_LABEL[rule.status]}</span>
              </div>
              <AutomationSummary rule={rule} />
              {(rule.last_fired_at || (rule.status === "active" && rule.next_check_at)) && (
                <p className="text-xs text-muted">
                  {rule.last_fired_at && `Último aviso: ${whenLabel(rule.last_fired_at)}. `}
                  {rule.status === "active" && rule.next_check_at && `Próxima revisión: ${whenLabel(rule.next_check_at)}.`}
                </p>
              )}
              {rule.last_error && <p className="text-xs text-danger [overflow-wrap:anywhere]">{rule.last_error}</p>}
              <div className="flex flex-wrap gap-2">
                {rule.status === "active" ? (
                  <button type="button" className="btn flex items-center gap-1.5" onClick={() => void act(() => api.pauseAutomation(rule.id))}>
                    <Pause className="size-4" /> Pausar
                  </button>
                ) : (
                  <button type="button" className="btn-primary" onClick={() => void activate(rule)}>
                    Activar
                  </button>
                )}
                <button
                  type="button"
                  className="btn flex items-center gap-1.5"
                  onClick={() => void act(() => api.testAutomation(rule.id), "Prueba lanzada: el resultado llega como aviso.")}
                >
                  <Play className="size-4" /> Probar
                </button>
                <button type="button" className="btn flex items-center gap-1.5" onClick={() => setEditing({ id: rule.id, spec: specOf(rule) })}>
                  <Pencil className="size-4" /> Editar
                </button>
                {rule.conversation_id && (
                  <button type="button" className="btn flex items-center gap-1.5" onClick={() => onOpenConversation?.(rule.conversation_id!)}>
                    <MessageSquareText className="size-4" /> Resultados
                  </button>
                )}
                {rule.trigger.kind === "hook" && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => {
                      if (rule.has_secret && !window.confirm("El secreto actual dejará de funcionar. ¿Crear otro?")) return;
                      void act(async () => setSecret({ id: rule.id, value: await api.automationSecret(rule.id) }));
                    }}
                  >
                    {rule.has_secret ? "Renovar secreto" : "Crear secreto"}
                  </button>
                )}
                <button
                  type="button"
                  className="btn-icon ml-auto hover:text-danger"
                  aria-label={`Borrar ${rule.name}`}
                  onClick={() => window.confirm(`¿Borrar «${rule.name}» y su historial?`) && void act(() => api.deleteAutomation(rule.id))}
                >
                  <Trash2 className="size-4" />
                </button>
              </div>
              {secret?.id === rule.id && <SecretBox value={secret.value} />}
              <RuleHistory api={api} rule={rule} />
            </li>
          ),
        )}
      </ul>
      {editing?.id === null ? (
        <RuleForm api={api} status={status} initial={editing.spec} id={null} onClose={() => setEditing(null)} onSaved={load} />
      ) : (
        <button type="button" className="btn flex items-center gap-2" onClick={() => setEditing({ id: null, spec: newSpec() })}>
          <Plus className="size-4" /> Nueva automatización
        </button>
      )}
    </section>
  );
}

function RuleHistory({ api, rule }: { api: ApiClient; rule: AutomationInfo }) {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState<AutomationEventInfo[] | null>(null);
  useEffect(() => {
    // `rule` cambia con cada aviso del motor: el historial abierto se pone al dia.
    if (open) api.automationEvents(rule.id).then(setEvents).catch((e: unknown) => toast.error(message(e)));
  }, [api, open, rule]);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="flex cursor-pointer items-center gap-1.5 text-xs text-muted">
        <History className="size-3.5" /> Historial
      </summary>
      {events?.length === 0 && <p className="mt-2 text-xs text-muted">Aún no ha pasado nada.</p>}
      <ul className="mt-2 max-h-64 space-y-1 overflow-y-auto text-xs" aria-label={`Historial de ${rule.name}`}>
        {events?.map((event) => (
          <li key={event.id} className="[overflow-wrap:anywhere]">
            <span className={event.status === "failed" || event.status === "interrupted" ? "text-danger" : ""}>{EVENT_LABEL[event.status] ?? event.status}</span>
            <span className="text-muted">
              {" "}
              · {whenLabel(event.created_at)} · {event.summary}
              {event.detail && ` · ${event.detail}`}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function RuleForm({
  api,
  status,
  initial,
  id,
  onClose,
  onSaved,
}: {
  api: ApiClient;
  status: AutomationsStatus | null;
  initial: AutomationSpec;
  id: string | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [spec, setSpec] = useState(initial);
  const [args, setArgs] = useState(() => (initial.trigger.kind === "watch" ? JSON.stringify(initial.trigger.args) : "{}"));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const { trigger, action } = spec;
  const condition = spec.condition ?? { op: "any", value: "" };
  const kind = triggerKind(trigger);
  const tools = status?.tools ?? [];
  const setTrigger = (patch: object) => setSpec({ ...spec, trigger: { ...trigger, ...patch } as AutomationSpec["trigger"] });

  const save = async () => {
    setError(null);
    setSaving(true);
    try {
      const body = structuredClone(spec);
      if (body.trigger.kind === "watch" && body.trigger.source === "mcp") {
        let parsed: unknown;
        try {
          parsed = JSON.parse(args || "{}");
        } catch {
          parsed = null;
        }
        if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
          throw new Error('Los argumentos tienen que ser un objeto JSON, p. ej. {"query": "is:unread"}.');
        }
        body.trigger.args = parsed as Record<string, unknown>;
      }
      await (id ? api.replaceAutomation(id, body) : api.createAutomation(body));
      onSaved();
      onClose();
    } catch (e) {
      setError(message(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="space-y-3 rounded-lg border border-accent p-3"
      aria-label={id ? "Editar automatización" : "Nueva automatización"}
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <label className="field">
        <span>Nombre</span>
        <input className="input" required maxLength={80} value={spec.name} onChange={(e) => setSpec({ ...spec, name: e.target.value })} />
      </label>
      <label className="field">
        <span>Cuándo</span>
        <select className="input" value={kind} onChange={(e) => setSpec({ ...spec, trigger: newTrigger(e.target.value as TriggerKind) })}>
          {TRIGGERS.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </select>
        <span className="text-xs text-muted">{TRIGGERS.find((t) => t.value === kind)?.hint}</span>
      </label>

      {trigger.kind === "folder" && (
        <>
          <label className="field">
            <span>Carpeta</span>
            <input className="input" required placeholder="C:\Users\…\Documentos" value={trigger.path} onChange={(e) => setTrigger({ path: e.target.value })} />
          </label>
          <label className="field">
            <span>Archivos</span>
            <input className="input" required placeholder="*.pdf" value={trigger.pattern} onChange={(e) => setTrigger({ pattern: e.target.value })} />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={trigger.recursive} onChange={(e) => setTrigger({ recursive: e.target.checked })} /> Incluir subcarpetas
          </label>
        </>
      )}
      {trigger.kind === "watch" && (
        <>
          {trigger.source === "web" ? (
            <label className="field">
              <span>Página</span>
              <input className="input" type="url" required placeholder="https://…" value={trigger.url} onChange={(e) => setTrigger({ url: e.target.value })} />
            </label>
          ) : (
            <>
              <label className="field">
                <span>Qué consultar</span>
                <select className="input" required value={trigger.tool} onChange={(e) => setTrigger({ tool: e.target.value })}>
                  <option value="">{tools.length ? "Elige…" : "No hay conectores con herramientas de solo lectura"}</option>
                  {tools.map((t) => (
                    <option key={t.name} value={t.name}>
                      {t.server}: {t.tool}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Argumentos (JSON)</span>
                <input className="input font-mono text-xs" value={args} onChange={(e) => setArgs(e.target.value)} />
              </label>
            </>
          )}
          <label className="field">
            <span>Mirar cada (minutos)</span>
            <input
              className="input"
              type="number"
              min={1}
              max={10080}
              required
              value={trigger.every_minutes}
              onChange={(e) => setTrigger({ every_minutes: Number(e.target.value) })}
            />
          </label>
          <label className="field">
            <span>Fijarse solo en las líneas con… (opcional)</span>
            <input className="input" placeholder="Precio" value={trigger.match_line} onChange={(e) => setTrigger({ match_line: e.target.value })} />
            <span className="text-xs text-muted">Evita avisos por anuncios, fechas o contadores.</span>
          </label>
        </>
      )}

      {trigger.kind !== "startup" && (
        <div className="flex flex-wrap gap-3">
          <label className="field">
            <span>Condición</span>
            <select
              className="input"
              value={condition.op}
              onChange={(e) => setSpec({ ...spec, condition: { ...condition, op: e.target.value as typeof condition.op } })}
            >
              <option value="any">Siempre</option>
              <option value="contains">Si contiene</option>
              <option value="above">Si el número supera</option>
              <option value="below">Si el número baja de</option>
            </select>
          </label>
          {condition.op !== "any" && (
            <label className="field">
              <span>Valor</span>
              <input className="input" required value={condition.value} onChange={(e) => setSpec({ ...spec, condition: { ...condition, value: e.target.value } })} />
            </label>
          )}
        </div>
      )}

      <label className="field">
        <span>Qué hace</span>
        <select className="input" value={action.kind} onChange={(e) => setSpec({ ...spec, action: { ...action, kind: e.target.value as typeof action.kind } })}>
          <option value="agent">Yarbis lo lee y me cuenta</option>
          <option value="notify">Solo avisarme (sin usar el modelo)</option>
        </select>
      </label>
      <label className="field">
        <span>{action.kind === "agent" ? "Instrucciones para Yarbis" : "Texto del aviso (opcional)"}</span>
        <textarea
          className="input"
          rows={3}
          required={action.kind === "agent"}
          placeholder={action.kind === "agent" ? "Dime qué cambió y si me conviene." : ""}
          value={action.prompt}
          onChange={(e) => setSpec({ ...spec, action: { ...action, prompt: e.target.value } })}
        />
      </label>
      {action.kind === "agent" && tools.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm">Qué más puede leer ({action.tools.length})</summary>
          <div className="mt-2 max-h-48 space-y-1 overflow-y-auto">
            {tools.map((t) => (
              <label key={t.name} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={action.tools.includes(t.name)}
                  onChange={(e) =>
                    setSpec({ ...spec, action: { ...action, tools: e.target.checked ? [...action.tools, t.name] : action.tools.filter((n) => n !== t.name) } })
                  }
                />
                {t.server}: {t.tool}
              </label>
            ))}
          </div>
        </details>
      )}
      {error && <p className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" className="btn-primary" disabled={saving}>
          {id ? "Guardar cambios" : "Crear"}
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Cancelar
        </button>
      </div>
      <p className="text-xs text-muted">No empieza hasta que la actives.</p>
    </form>
  );
}
