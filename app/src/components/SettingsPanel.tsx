import { X } from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import { MODES, type Mode, type SettingsView } from "../api/types";
import { DesktopSection, ensureStartsWithSystem } from "./DesktopSection";
import { ExtensionsSection } from "./ExtensionsSection";
import { ForgeSection } from "./ForgeSection";
import { MemorySection } from "./MemorySection";
import { ProactiveSection } from "./ProactiveSection";
import { RemoteSection } from "./RemoteSection";
import { LegacyImportSection } from "./LegacyImportSection";
import { setUpdateChannel, updateChannel } from "./UpdateBanner";

export function SettingsPanel({ api, onClose, onSaved }: { api: ApiClient; onClose: () => void; onSaved: () => void }) {
  const [view, setView] = useState<SettingsView | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    // Ignorar respuestas tardias: si llegan despues de que el usuario edite,
    // pisarian el formulario (y "Guardar" enviaria los valores viejos).
    let stale = false;
    api
      .getSettings()
      .then((v) => !stale && setView((current) => current ?? v))
      .catch((e: unknown) => !stale && setStatus(String(e)));
    return () => {
      stale = true;
    };
  }, [api]);

  const providerId = view?.settings.default_provider;
  useEffect(() => {
    if (!providerId) return;
    setModels([]);
    api
      .listModels(providerId)
      .then((list) => setModels(list.map((m) => m.id)))
      .catch(() => setModels([]));
  }, [api, providerId]);

  if (!view) return <div className="p-6 text-muted">{status ?? "Cargando…"}</div>;
  const settings = view.settings;
  const provider = settings.providers.find((p) => p.id === settings.default_provider);

  const update = (patch: Partial<typeof settings>) => setView({ ...view, settings: { ...settings, ...patch } });
  const setModel = (model: string) =>
    update({ providers: settings.providers.map((p) => (p.id === provider?.id ? { ...p, default_model: model } : p)) });

  const save = async () => {
    try {
      setView(await api.putSettings(settings));
      for (const [name, value] of Object.entries(secretDrafts)) if (value) await api.putSecret(name, value);
      setSecretDrafts({});
      setView(await api.getSettings());
      const notice =
        settings.remote.enabled || settings.telegram.enabled ? await ensureStartsWithSystem().catch(() => null) : null;
      setStatus(notice ? `Guardado. ${notice}` : "Guardado.");
      onSaved();
    } catch (e) {
      setStatus(String(e));
    }
  };

  const lines = (values: string[]) => values.join("\n");
  const parse = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center border-b border-border px-5 py-3">
        <h1 className="font-medium">Ajustes</h1>
        <button type="button" aria-label="Cerrar ajustes" className="btn-icon ml-auto" onClick={onClose}>
          <X className="size-5" />
        </button>
      </header>
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-8 px-5 py-6">
          <section className="space-y-3">
            <h2 className="section-title">Modelo</h2>
            <label className="field">
              <span>Proveedor</span>
              <select className="input" aria-label="Proveedor" value={settings.default_provider} onChange={(e) => update({ default_provider: e.target.value })}>
                {settings.providers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label ?? p.id}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Modelo</span>
              <input className="input" aria-label="Modelo" list="model-options" value={provider?.default_model ?? ""} onChange={(e) => setModel(e.target.value)} />
              <datalist id="model-options">
                {models.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </label>
          </section>

          <section className="space-y-3">
            <h2 className="section-title">Claves</h2>
            {view.secrets.map((secret) => (
              <label key={secret.name} className="field">
                <span>
                  {secret.name} {secret.configured ? <em className="text-ok">(configurada)</em> : <em className="text-muted">(sin configurar)</em>}
                </span>
                <input
                  className="input"
                  type="password"
                  autoComplete="off"
                  placeholder={secret.configured ? "••••••••" : "Pega la clave"}
                  value={secretDrafts[secret.name] ?? ""}
                  onChange={(e) => setSecretDrafts({ ...secretDrafts, [secret.name]: e.target.value })}
                />
              </label>
            ))}
            <p className="text-xs text-muted">Se guardan en el almacen de credenciales del sistema, nunca en texto plano.</p>
          </section>

          <section className="space-y-3">
            <h2 className="section-title">Permisos</h2>
            <label className="field">
              <span>Modo por defecto</span>
              <select
                className="input"
                aria-label="Modo por defecto"
                value={settings.permissions.mode}
                onChange={(e) => update({ permissions: { ...settings.permissions, mode: e.target.value as Mode } })}
              >
                {MODES.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label} — {m.hint}
                  </option>
                ))}
              </select>
            </label>
            {(["allow", "ask", "deny"] as const).map((kind) => (
              <label key={kind} className="field">
                <span>Reglas {kind} (una por linea, p. ej. shell(git status*))</span>
                <textarea
                  className="input font-mono text-sm"
                  rows={3}
                  value={lines(settings.permissions[kind] ?? [])}
                  onChange={(e) => update({ permissions: { ...settings.permissions, [kind]: parse(e.target.value) } })}
                />
              </label>
            ))}
          </section>

          <section className="space-y-3">
            <h2 className="section-title">Workspace</h2>
            <label className="field">
              <span>Carpeta de trabajo</span>
              <input className="input" value={settings.workspace ?? ""} onChange={(e) => update({ workspace: e.target.value || null })} />
            </label>
          </section>

          <DesktopSection api={api} />
          <ExtensionsSection api={api} settings={settings} update={update} />
          <MemorySection api={api} settings={settings} update={update} />
          <ForgeSection api={api} />
          <ProactiveSection api={api} settings={settings} update={update} />
          <RemoteSection api={api} settings={settings} update={update} />
          <LegacyImportSection api={api} />

          <section className="space-y-3">
            <h2 className="section-title">Actualizaciones</h2>
            <label className="field">
              <span>Canal</span>
              <select className="input" aria-label="Canal de actualizaciones" defaultValue={updateChannel()} onChange={(e) => setUpdateChannel(e.target.value as "stable" | "beta" | "alpha")}>
                <option value="stable">Estable</option>
                <option value="beta">Beta</option>
                <option value="alpha">Alfa (pruebas)</option>
              </select>
            </label>
          </section>

          <div className="flex items-center gap-3">
            <button type="button" className="btn-primary" onClick={() => void save()}>
              Guardar
            </button>
            {status && <span className="text-sm text-muted">{status}</span>}
          </div>
        </div>
      </div>
    </div>
  );
}
