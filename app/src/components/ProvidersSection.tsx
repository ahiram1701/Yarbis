import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import type { ApiClient } from "../api/client";
import type { ProviderSettings } from "../api/types";

const BUILTIN = new Set(["ollama", "ollama-cloud", "puter"]);
const PRESETS = [
  { label: "LM Studio", id: "lmstudio", url: "http://localhost:1234/v1", key: false },
  { label: "OpenRouter", id: "openrouter", url: "https://openrouter.ai/api/v1", key: true },
  { label: "OpenAI", id: "openai", url: "https://api.openai.com/v1", key: true },
  { label: "Groq", id: "groq", url: "https://api.groq.com/openai/v1", key: true },
];

/** Proveedores: editar URL/nombre, probar la conexion y anadir uno compatible con OpenAI. */
export function ProvidersSection({
  api,
  providers,
  defaultProvider,
  onChange,
  secretDrafts,
  setSecretDraft,
}: {
  api: ApiClient;
  providers: ProviderSettings[];
  defaultProvider: string;
  onChange: (providers: ProviderSettings[]) => void;
  secretDrafts: Record<string, string>;
  setSecretDraft: (name: string, value: string) => void;
}) {
  const [tests, setTests] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState({ id: "", label: "", url: "", key: "" });
  const [error, setError] = useState<string | null>(null);

  const patch = (id: string, change: Partial<ProviderSettings>) =>
    onChange(providers.map((p) => (p.id === id ? { ...p, ...change } : p)));

  const test = async (id: string) => {
    setTests({ ...tests, [id]: "Probando…" });
    try {
      const models = await api.listModels(id);
      setTests((t) => ({ ...t, [id]: `Conecta: ${models.length} modelo${models.length === 1 ? "" : "s"}.` }));
    } catch (e) {
      setTests((t) => ({ ...t, [id]: String(e instanceof Error ? e.message : e) }));
    }
  };

  const add = () => {
    const id = draft.id.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(id)) return setError("El id: minúsculas, números, - o _ (p. ej. openrouter).");
    if (providers.some((p) => p.id === id)) return setError(`Ya existe un proveedor «${id}».`);
    if (!/^https?:\/\//.test(draft.url.trim())) return setError("La URL debe empezar por http:// o https:// (suele acabar en /v1).");
    const secretName = draft.key.trim() ? `${id}-api-key` : null;
    onChange([
      ...providers,
      { id, kind: "openai_compat", label: draft.label.trim() || id, base_url: draft.url.trim().replace(/\/$/, ""), secret_name: secretName, default_model: "", context_tokens: 0 },
    ]);
    if (secretName) setSecretDraft(secretName, draft.key.trim());
    setDraft({ id: "", label: "", url: "", key: "" });
    setError(null);
  };

  return (
    <section className="space-y-4">
      <h2 className="section-title">Proveedores</h2>
      {providers.map((p) => (
        <div key={p.id} className="space-y-2 rounded-lg border border-border p-3" data-testid="provider">
          <div className="flex items-center gap-2">
            <input
              className="input py-1 font-medium"
              aria-label={`Nombre de ${p.id}`}
              value={p.label}
              onChange={(e) => patch(p.id, { label: e.target.value })}
            />
            {p.id === defaultProvider && <span className="shrink-0 text-xs text-accent">por defecto</span>}
            {!BUILTIN.has(p.id) && (
              <button
                type="button"
                className="btn-icon shrink-0"
                aria-label={`Quitar ${p.label || p.id}`}
                disabled={p.id === defaultProvider}
                title={p.id === defaultProvider ? "Elige otro modelo por defecto antes de quitarlo" : "Quitar"}
                onClick={() => onChange(providers.filter((x) => x.id !== p.id))}
              >
                <Trash2 className="size-4" />
              </button>
            )}
          </div>
          {p.kind !== "fake" && (
            <label className="field">
              <span>{p.kind === "puter" ? "URL del Worker de Puter" : "URL (compatible con OpenAI)"}</span>
              <input className="input font-mono text-sm" aria-label={`URL de ${p.id}`} value={p.base_url} onChange={(e) => patch(p.id, { base_url: e.target.value })} />
            </label>
          )}
          {p.secret_name && (
            <label className="field">
              <span>Clave ({p.secret_name})</span>
              <input
                className="input"
                type="password"
                autoComplete="off"
                placeholder="Deja vacío para no cambiarla"
                value={secretDrafts[p.secret_name] ?? ""}
                onChange={(e) => setSecretDraft(p.secret_name ?? "", e.target.value)}
              />
            </label>
          )}
          <details className="text-sm">
            <summary className="cursor-pointer text-muted">Conversaciones largas</summary>
            <label className="field mt-2">
              <span>Ventana de contexto (tokens)</span>
              <input
                className="input"
                type="number"
                min={0}
                step={1024}
                inputMode="numeric"
                aria-label={`Ventana de contexto de ${p.id}`}
                placeholder="Automática"
                value={p.context_tokens || ""}
                onChange={(e) => patch(p.id, { context_tokens: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
              />
            </label>
            <p className="mt-1 text-xs text-muted">Cuando la conversación no cabe, Yarbis resume lo antiguo para el modelo. Déjalo vacío salvo que sepas el tamaño exacto.</p>
          </details>
          <div className="flex items-center gap-3 text-sm">
            <button type="button" className="btn" onClick={() => void test(p.id)}>
              Probar conexión
            </button>
            {tests[p.id] && <span className="text-muted">{tests[p.id]}</span>}
          </div>
        </div>
      ))}
      <p className="text-xs text-muted">«Probar conexión» usa lo guardado: guarda antes si cambiaste la URL o la clave.</p>

      <details className="rounded-lg border border-dashed border-border p-3">
        <summary className="cursor-pointer text-sm font-medium">Añadir proveedor compatible con OpenAI</summary>
        <div className="mt-3 space-y-2">
          <div className="flex flex-wrap gap-2">
            {PRESETS.filter((x) => !providers.some((p) => p.id === x.id)).map((x) => (
              <button key={x.id} type="button" className="btn text-xs" onClick={() => setDraft({ id: x.id, label: x.label, url: x.url, key: "" })}>
                {x.label}
              </button>
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <input className="input" aria-label="Id del proveedor" placeholder="id (p. ej. openrouter)" value={draft.id} onChange={(e) => setDraft({ ...draft, id: e.target.value })} />
            <input className="input" aria-label="Nombre del proveedor" placeholder="Nombre visible" value={draft.label} onChange={(e) => setDraft({ ...draft, label: e.target.value })} />
          </div>
          <input className="input font-mono text-sm" aria-label="URL del proveedor" placeholder="https://…/v1" value={draft.url} onChange={(e) => setDraft({ ...draft, url: e.target.value })} />
          <input className="input" type="password" autoComplete="off" aria-label="Clave del proveedor" placeholder="Clave (si la pide)" value={draft.key} onChange={(e) => setDraft({ ...draft, key: e.target.value })} />
          {error && <p className="text-sm text-danger">{error}</p>}
          <button type="button" className="btn flex items-center gap-1" onClick={add}>
            <Plus className="size-4" /> Añadir (y luego Guardar)
          </button>
        </div>
      </details>
    </section>
  );
}
