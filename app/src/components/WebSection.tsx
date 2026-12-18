import { useState } from "react";
import type { ApiClient } from "../api/client";
import type { SettingsView, Settings, WebSettings } from "../api/types";

const BACKENDS: { id: WebSettings["search_backend"]; label: string }[] = [
  { id: "auto", label: "Automático (el primero con clave; si no, Wikipedia)" },
  { id: "tavily", label: "Tavily (clave gratuita, pensado para IA)" },
  { id: "brave", label: "Brave Search (clave gratuita)" },
  { id: "ollama", label: "Ollama (usa tu clave de Ollama Cloud)" },
  { id: "searxng", label: "SearXNG (tu propio buscador)" },
  { id: "wikipedia", label: "Solo Wikipedia" },
];

/** Ajustes → Búsqueda web: motor, URL de SearXNG y claves. */
export function WebSection({
  api,
  settings,
  secrets,
  update,
}: {
  api: ApiClient;
  settings: Settings;
  secrets: SettingsView["secrets"];
  update: (patch: Partial<Settings>) => void;
}) {
  const web = settings.web;
  const set = (patch: Partial<WebSettings>) => update({ web: { ...web, ...patch } });
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Record<string, boolean>>({});
  const has = (name: string) => saved[name] ?? secrets.some((s) => s.name === name && s.configured);

  const saveKey = async (name: string) => {
    const value = keys[name]?.trim();
    if (!value) return;
    await api.putSecret(name, value);
    setKeys((k) => ({ ...k, [name]: "" }));
    setSaved((s) => ({ ...s, [name]: true }));
  };

  const keyField = (name: string, label: string, link: string) => (
    <label className="field">
      <span>
        {label} {has(name) ? <span className="text-success">· guardada</span> : null} ·{" "}
        <a className="text-accent underline" href={link} target="_blank" rel="noreferrer">
          conseguir una
        </a>
      </span>
      <div className="flex gap-2">
        <input
          className="input"
          type="password"
          autoComplete="off"
          aria-label={label}
          placeholder={has(name) ? "•••••••• (escribe para cambiarla)" : "Pega la clave"}
          value={keys[name] ?? ""}
          onChange={(e) => setKeys((k) => ({ ...k, [name]: e.target.value }))}
        />
        <button type="button" className="btn" disabled={!keys[name]?.trim()} onClick={() => void saveKey(name)}>
          Guardar
        </button>
      </div>
    </label>
  );

  return (
    <section className="space-y-4">
      <h2 className="section-title">Búsqueda web</h2>
      <p className="text-sm text-muted">
        Yarbis busca en la web cuando hace falta (noticias, precios, datos de hoy) y cita las fuentes con [n]. El botón del
        telescopio, junto al chat, hace una investigación a fondo con varios subagentes y entrega un informe.
      </p>
      <label className="field">
        <span>Buscador</span>
        <select className="input" aria-label="Buscador" value={web.search_backend} onChange={(e) => set({ search_backend: e.target.value as WebSettings["search_backend"] })}>
          {BACKENDS.map((b) => (
            <option key={b.id} value={b.id}>
              {b.label}
            </option>
          ))}
        </select>
      </label>
      {(web.search_backend === "auto" || web.search_backend === "tavily") && keyField(web.tavily_secret, "Clave de Tavily", "https://app.tavily.com")}
      {(web.search_backend === "auto" || web.search_backend === "brave") && keyField(web.brave_secret, "Clave de Brave Search", "https://brave.com/search/api/")}
      {(web.search_backend === "auto" || web.search_backend === "searxng") && (
        <label className="field">
          <span>URL de SearXNG (con el formato JSON activado)</span>
          <input className="input" aria-label="URL de SearXNG" placeholder="http://localhost:8888" value={web.searxng_url} onChange={(e) => set({ searxng_url: e.target.value.trim() })} />
        </label>
      )}
      {web.search_backend === "ollama" && (
        <p className="text-sm text-muted">Usa la clave de Ollama Cloud de Ajustes → Claves.</p>
      )}
    </section>
  );
}
