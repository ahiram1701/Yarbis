import { Zap } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { AutomationInfo, AutomationSecret } from "../api/types";
import { describeAccess, describeAction, describeTrigger, STATUS_LABEL } from "../lib/automations";
import { CopyButton } from "./CopyButton";

/** Lo que se aprueba al activar: que vigila, que hace y a que tiene acceso. */
export function AutomationSummary({ rule }: { rule: AutomationInfo }) {
  return (
    <div className="space-y-1 text-sm [overflow-wrap:anywhere]">
      <p>{describeTrigger(rule)}</p>
      <p className="text-muted">{describeAction(rule)}</p>
      <p className="text-xs text-muted">{describeAccess(rule)}</p>
    </div>
  );
}

export function SecretBox({ value }: { value: AutomationSecret }) {
  const example = `Invoke-RestMethod -Method Post -Uri "${value.url}" -Headers @{ Authorization = "Bearer ${value.secret}" } -Body '{"mensaje":"hola"}'`;
  return (
    <div className="space-y-2 rounded-lg bg-hover p-3 text-xs" data-testid="automation-secret">
      <p>Copia el secreto ahora: no se vuelve a mostrar.</p>
      {[
        ["Dirección", value.url],
        ["Secreto", value.secret],
        ["Ejemplo en PowerShell", example],
      ].map(([label, text]) => (
        <div key={label} className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <span className="text-muted">{label}</span>
            <code className="block font-mono [overflow-wrap:anywhere]">{text}</code>
          </div>
          <CopyButton text={text!} label={`Copiar ${label!.toLowerCase()}`} />
        </div>
      ))}
    </div>
  );
}

/** Activa la version que se esta viendo; en un webhook sin secreto, lo crea y lo devuelve. */
export async function activateRule(api: ApiClient, rule: AutomationInfo): Promise<AutomationSecret | null> {
  await api.activateAutomation(rule.id, rule.version);
  return rule.trigger.kind === "hook" && !rule.has_secret ? api.automationSecret(rule.id) : null;
}

/** Propuesta de Yarbis en el chat: se revisa y se activa sin ir a Ajustes. */
export function AutomationCard({ api, id }: { api: ApiClient; id: string }) {
  const [rule, setRule] = useState<AutomationInfo | null | undefined>(undefined);
  const [secret, setSecret] = useState<AutomationSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    () =>
      api
        .listAutomations()
        .then((list) => setRule(list.find((r) => r.id === id) ?? null))
        .catch((e: unknown) => setError(String(e))),
    [api, id],
  );
  useEffect(() => {
    void load();
    return api.onEngineEvent((e) => (e.type === "automation.changed" || e.type === "resync") && void load());
  }, [api, load]);

  const run = async (action: () => Promise<AutomationSecret | null>) => {
    setError(null);
    try {
      setSecret(await action());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    await load();
  };

  return (
    <div className="my-2 max-w-xl space-y-2 rounded-lg border border-border bg-panel p-3" data-testid="automation-card">
      <div className="flex items-center gap-2 text-sm">
        <Zap className="size-4 shrink-0 text-accent" />
        <span className="min-w-0 truncate font-medium">{rule?.name ?? "Automatización"}</span>
        {rule && <span className="ml-auto shrink-0 text-xs text-muted">{STATUS_LABEL[rule.status]}</span>}
      </div>
      {rule === null && <p className="text-xs text-muted">Esta automatización ya no existe.</p>}
      {rule && <AutomationSummary rule={rule} />}
      {rule?.status === "proposed" && (
        <div className="flex gap-2">
          <button type="button" className="btn-primary" onClick={() => void run(() => activateRule(api, rule))}>
            Activar
          </button>
          <button type="button" className="btn" onClick={() => void api.deleteAutomation(rule.id).then(load, (e: unknown) => setError(String(e)))}>
            Descartar
          </button>
        </div>
      )}
      {/* Activada sola («Todo permitido»): el secreto lo ves tu aqui, nunca pasa por el modelo. */}
      {rule?.status === "active" && rule.trigger.kind === "hook" && !rule.has_secret && !secret && (
        <button type="button" className="btn-primary" onClick={() => void run(() => api.automationSecret(rule.id))}>
          Crear secreto
        </button>
      )}
      {secret && <SecretBox value={secret} />}
      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
