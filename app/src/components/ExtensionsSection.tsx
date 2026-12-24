import { LogOut, Plug, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { CatalogEntry, McpServerConfig, McpServerStatus, PluginInfo, Settings, SkillInfo } from "../api/types";

const STATE: Record<string, string> = {
  connecting: "conectando…",
  connected: "conectado",
  auth_required: "requiere autorizacion",
  error: "error",
  stopped: "detenido",
};

type Props = { api: ApiClient; settings: Settings; update: (patch: Partial<Settings>) => void };

function fromCatalog(entry: CatalogEntry, values: Record<string, string>): McpServerConfig {
  const fill = (s: string) => s.replace(/\{(\w+)\}/g, (_, k: string) => values[k] ?? "");
  const clientId = fill(entry.server.oauth_client_id ?? "").trim();
  return { ...entry.server, args: (entry.server.args ?? []).map(fill), oauth_client_id: clientId, enabled: true };
}

/** Conectores MCP, skills y plugins. Los cambios de configuracion se aplican con "Guardar". */
export function ExtensionsSection({ api, settings, update }: Props) {
  const [status, setStatus] = useState<McpServerStatus[]>([]);
  const [catalog, setCatalog] = useState<CatalogEntry[]>([]);
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [preset, setPreset] = useState("");
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [custom, setCustom] = useState("");
  const [source, setSource] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  const servers = settings.mcp_servers ?? [];
  const refresh = useCallback(() => {
    api.mcpStatus().then(setStatus).catch(() => setStatus([]));
    api.listSkills().then(setSkills).catch(() => setSkills([]));
    api.listPlugins().then(setPlugins).catch(() => setPlugins([]));
  }, [api]);

  useEffect(() => {
    refresh();
    api.mcpCatalog().then(setCatalog).catch(() => setCatalog([]));
    const timer = setInterval(() => api.mcpStatus().then(setStatus).catch(() => undefined), 3000);
    return () => clearInterval(timer);
  }, [api, refresh]);

  const setServers = (next: McpServerConfig[]) => update({ mcp_servers: next });
  const entry = catalog.find((c) => c.id === preset);

  const addPreset = () => {
    if (!entry) return;
    if (servers.some((s) => s.name === entry.server.name)) return setMessage(`Ya existe un servidor ${entry.server.name}`);
    const missing = entry.inputs.find((i) => !inputs[i.key]?.trim());
    if (missing) return setMessage(`Falta: ${missing.label}`);
    setServers([...servers, fromCatalog(entry, inputs)]);
    setPreset("");
    setInputs({});
    setMessage(entry.secrets.length ? `Guarda y luego configura la clave ${entry.secrets.join(", ")} en Claves.` : "Pulsa Guardar para conectar.");
  };

  const addCustom = () => {
    try {
      const parsed = JSON.parse(custom) as McpServerConfig;
      if (!parsed.name) throw new Error("falta name");
      setServers([...servers.filter((s) => s.name !== parsed.name), parsed]);
      setCustom("");
      setMessage("Pulsa Guardar para conectar.");
    } catch (e) {
      setMessage(`JSON invalido: ${String(e)}`);
    }
  };

  const toggleList = (key: "disabled_skills" | "disabled_plugins", name: string, enabled: boolean) => {
    const list = settings[key] ?? [];
    update({ [key]: enabled ? list.filter((n) => n !== name) : [...list, name] });
  };

  const live = (name: string) => status.find((s) => s.name === name);
  const pluginServers = status.filter((s) => s.plugin);

  return (
    <>
      <section className="space-y-3">
        <h2 className="section-title">Conectores (MCP)</h2>
        <ul className="space-y-2" aria-label="Servidores MCP">
          {[...servers.map((s) => ({ name: s.name, config: s })), ...pluginServers.map((s) => ({ name: s.name, config: null }))].map(({ name, config }) => {
            const st = live(name);
            return (
              <li key={name} className="rounded-lg border border-border px-3 py-2 text-sm" data-testid="mcp-server">
                <div className="flex items-center gap-2">
                  <Plug className="size-4 text-accent" />
                  <span className="font-medium">{name}</span>
                  <span className="text-xs text-muted">
                    {config && !config.enabled ? "desactivado" : st ? STATE[st.state] : "sin guardar"}
                    {st?.plugin ? ` · plugin ${st.plugin}` : ""}
                    {st && st.tools.length > 0 ? ` · ${st.tools.length} herramientas` : ""}
                  </span>
                  <span className="ml-auto flex gap-1">
                    {config && (
                      <label className="flex items-center gap-1 text-xs">
                        <input type="checkbox" checked={config.enabled ?? true} onChange={(e) => setServers(servers.map((s) => (s.name === name ? { ...s, enabled: e.target.checked } : s)))} />
                        activo
                      </label>
                    )}
                    {st && (
                      <button type="button" className="btn-icon" aria-label={`Reconectar ${name}`} onClick={() => void api.mcpReconnect(name).then(refresh)}>
                        <RefreshCw className="size-4" />
                      </button>
                    )}
                    {st && config?.oauth && st.state === "connected" && (
                      <button type="button" className="btn-icon" aria-label={`Cerrar sesión en ${name}`} title="Cerrar sesión y volver a entrar" onClick={() => void api.mcpLogout(name).then(refresh)}>
                        <LogOut className="size-4" />
                      </button>
                    )}
                    {config && (
                      <button type="button" className="btn-icon" aria-label={`Quitar ${name}`} onClick={() => setServers(servers.filter((s) => s.name !== name))}>
                        <Trash2 className="size-4" />
                      </button>
                    )}
                  </span>
                </div>
                {st?.error && <p className="mt-1 text-xs text-danger">{st.error}</p>}
                {st?.auth_url && (
                  <p className="mt-1 text-xs">
                    <a className="text-accent underline" href={st.auth_url} target="_blank" rel="noreferrer">
                      Autorizar en el navegador
                    </a>
                  </p>
                )}
              </li>
            );
          })}
          {servers.length === 0 && pluginServers.length === 0 && <li className="text-sm text-muted">Sin conectores.</li>}
        </ul>
        <div className="space-y-2 rounded-lg border border-dashed border-border p-3">
          <label className="field">
            <span>Añadir desde el catálogo</span>
            <select className="input" aria-label="Catálogo MCP" value={preset} onChange={(e) => setPreset(e.target.value)}>
              <option value="">Elige un conector…</option>
              {catalog.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} — {c.description}
                </option>
              ))}
            </select>
          </label>
          {entry && (
            <>
              {entry.requires && <p className="text-xs text-muted">Necesita: {entry.requires}</p>}
              {(entry.steps ?? []).length > 0 && (
                <div className="space-y-1 text-xs" data-testid="connector-steps">
                  <ol className="list-decimal space-y-1 pl-5">
                    {entry.steps?.map((step) => (
                      <li key={step} className="break-words">{step}</li>
                    ))}
                  </ol>
                  {entry.help_url && (
                    <a className="text-accent underline" href={entry.help_url} target="_blank" rel="noreferrer">
                      Guía oficial
                    </a>
                  )}
                </div>
              )}
              {entry.inputs.map((i) => (
                <input key={i.key} className="input" aria-label={i.label} placeholder={i.label} value={inputs[i.key] ?? ""} onChange={(e) => setInputs({ ...inputs, [i.key]: e.target.value })} />
              ))}
              <button type="button" className="btn" onClick={addPreset}>
                Añadir {entry.label}
              </button>
            </>
          )}
          <details>
            <summary className="cursor-pointer text-xs">Servidor personalizado (JSON)</summary>
            <textarea
              className="input mt-2 font-mono text-xs"
              rows={5}
              aria-label="Servidor MCP personalizado"
              placeholder={'{"name": "mio", "transport": "stdio", "command": "npx", "args": ["-y", "paquete"], "risk": "external"}'}
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
            />
            <button type="button" className="btn mt-2" aria-label="Añadir servidor personalizado" onClick={addCustom}>
              Añadir
            </button>
          </details>
        </div>
        <p className="text-xs text-muted">
          Las herramientas MCP se llaman mcp__servidor__herramienta. Con riesgo "external" siempre preguntan; para confiar en un servidor, añade una regla allow como mcp__github__*.
        </p>
        {message && <p className="text-sm text-muted">{message}</p>}
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Skills</h2>
        <ul className="space-y-1" aria-label="Skills">
          {skills.map((s) => (
            <li key={s.name} className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                aria-label={`Activar skill ${s.name}`}
                checked={!(settings.disabled_skills ?? []).includes(s.name)}
                onChange={(e) => toggleList("disabled_skills", s.name, e.target.checked)}
              />
              <span>
                <span className="font-medium">{s.name}</span> <span className="text-xs text-muted">({s.source})</span>
                <br />
                <span className="text-muted">{s.description}</span>
              </span>
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted">Añade las tuyas como carpetas con SKILL.md en la carpeta skills de Yarbis o en .yarbis/skills del workspace.</p>
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Plugins</h2>
        <ul className="space-y-2" aria-label="Plugins">
          {plugins.map((p) => (
            <li key={p.name} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm" data-testid="plugin">
              <input type="checkbox" aria-label={`Activar plugin ${p.name}`} checked={!(settings.disabled_plugins ?? []).includes(p.name)} onChange={(e) => toggleList("disabled_plugins", p.name, e.target.checked)} />
              <span className="font-medium">{p.name}</span>
              <span className="text-xs text-muted">
                v{p.version} · {p.skills.length} skills · {p.agents.length} agentes · {p.mcp_servers.length} MCP
              </span>
              <button
                type="button"
                className="btn-icon ml-auto"
                aria-label={`Desinstalar ${p.name}`}
                onClick={() => window.confirm(`¿Desinstalar ${p.name}?`) && void api.removePlugin(p.name).then(refresh)}
              >
                <Trash2 className="size-4" />
              </button>
            </li>
          ))}
          {plugins.length === 0 && <li className="text-sm text-muted">Sin plugins.</li>}
        </ul>
        <div className="flex gap-2">
          <input className="input" aria-label="Origen del plugin" placeholder="Carpeta local o URL https de git" value={source} onChange={(e) => setSource(e.target.value)} />
          <button
            type="button"
            className="btn"
            onClick={() =>
              void api
                .installPlugin(source)
                .then((list) => {
                  setPlugins(list);
                  setSource("");
                  setMessage(null);
                  refresh();
                })
                .catch((e: unknown) => setMessage(String(e)))
            }
          >
            Instalar
          </button>
        </div>
        <p className="text-xs text-muted">Instala solo plugins de confianza: pueden ejecutar servidores MCP en tu equipo.</p>
      </section>
    </>
  );
}
