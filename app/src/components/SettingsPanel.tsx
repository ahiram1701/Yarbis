import { X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import { MODES, type Mode, type ProviderSettings, type Settings, type SettingsView } from "../api/types";
import { iconKey, renderAppIcon, syncAppIcon } from "../lib/app-icon";
import { applyAppearance, type Appearance } from "../lib/appearance";
import { isDesktop } from "../lib/desktop";
import { AppearanceSection } from "./AppearanceSection";
import { DesktopSection, ensureStartsWithSystem } from "./DesktopSection";
import { ExtensionsSection } from "./ExtensionsSection";
import { ForgeSection } from "./ForgeSection";
import { LegacyImportSection } from "./LegacyImportSection";
import { MemorySection } from "./MemorySection";
import { ModelPicker } from "./ModelPicker";
import { ProactiveSection } from "./ProactiveSection";
import { ProvidersSection } from "./ProvidersSection";
import { RemoteSection } from "./RemoteSection";
import { autoUpdate, setAutoUpdate, setUpdateChannel, updateChannel } from "./UpdateBanner";

const SECTIONS = [
  { id: "general", label: "General" },
  { id: "appearance", label: "Apariencia" },
  { id: "models", label: "Modelos" },
  { id: "keys", label: "Claves" },
  { id: "permissions", label: "Permisos" },
  { id: "extensions", label: "Extensiones" },
  { id: "memory", label: "Memoria" },
  { id: "forge", label: "Forja" },
  { id: "proactive", label: "Proactivo y Telegram" },
  { id: "mobile", label: "Movil" },
  { id: "advanced", label: "Avanzado" },
] as const;
export type SettingsSectionId = (typeof SECTIONS)[number]["id"];

export function SettingsPanel({
  api,
  onClose,
  onSaved,
  initialSection = "general",
}: {
  api: ApiClient;
  onClose: () => void;
  onSaved: () => void;
  initialSection?: SettingsSectionId;
}) {
  const [view, setView] = useState<SettingsView | null>(null);
  const [saved, setSaved] = useState<string>("");
  const [customIcon, setCustomIcon] = useState<string | null>(null);
  const [iconVersion, setIconVersion] = useState<number | null>(null);
  useEffect(() => {
    api.appIconStatus().then((s) => setIconVersion(s.version ?? null)).catch(() => {});
  }, [api]);
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [section, setSection] = useState<SettingsSectionId>(initialSection);

  useEffect(() => {
    // Ignorar respuestas tardias: si llegan despues de que el usuario edite,
    // pisarian el formulario (y "Guardar" enviaria los valores viejos).
    let stale = false;
    api
      .getSettings()
      .then((v) => {
        if (stale) return;
        setView((current) => current ?? v);
        setSaved((current) => current || JSON.stringify(v.settings));
      })
      .catch((e: unknown) => !stale && setStatus(String(e)));
    return () => {
      stale = true;
    };
  }, [api]);

  // Vista previa de la apariencia: si se sale sin guardar, se vuelve a la guardada.
  const savedRef = useRef(saved);
  savedRef.current = saved;
  useEffect(
    () => () => {
      if (!savedRef.current) return;
      const last = (JSON.parse(savedRef.current) as Settings).appearance;
      applyAppearance(last, { persist: false });
    },
    [],
  );

  const dirty = useMemo(
    () =>
      !!view && (JSON.stringify(view.settings) !== saved || Object.values(secretDrafts).some(Boolean) || customIcon !== null),
    [view, saved, secretDrafts, customIcon],
  );

  if (!view) return <div className="p-6 text-muted">{status ?? "Cargando…"}</div>;
  const settings = view.settings;
  const provider = settings.providers.find((p) => p.id === settings.default_provider);

  const update = (patch: Partial<Settings>) => {
    setView({ ...view, settings: { ...settings, ...patch } });
    setStatus(null);
  };
  const setDefaultModel = (providerId: string, model: string) =>
    update({
      default_provider: providerId,
      providers: settings.providers.map((p) => (p.id === providerId ? { ...p, default_model: model } : p)),
    });

  /** Sube (o quita) el icono de la app si lo que lo determina cambio. */
  const saveIcon = async () => {
    const look = settings.appearance as Appearance;
    const before = saved ? ((JSON.parse(saved) as Settings).appearance as Appearance) : null;
    const changed = customIcon !== null || !before || iconKey(before) !== iconKey(look) || (look.app_icon !== "orb" && iconVersion === null);
    if (!changed) return;
    if (look.app_icon === "orb") {
      if (iconVersion !== null) setIconVersion((await api.removeAppIcon()).version ?? null);
    } else if (look.app_icon !== "custom" || customIcon) {
      const status = await api.putAppIcon(await renderAppIcon(look, customIcon));
      setIconVersion(status.version ?? null);
      setCustomIcon(null);
    }
    // Aplicarlo ya (ventana, bandeja, favicon), sin esperar a los avisos del motor.
    await syncAppIcon(api).catch(() => {});
  };

  const save = async () => {
    try {
      setView(await api.putSettings(settings));
      await saveIcon();
      for (const [name, value] of Object.entries(secretDrafts)) if (value) await api.putSecret(name, value);
      setSecretDrafts({});
      const fresh = await api.getSettings();
      setView(fresh);
      setSaved(JSON.stringify(fresh.settings));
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
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <nav aria-label="Secciones de ajustes" className="shrink-0 overflow-x-auto border-b border-border md:w-52 md:border-b-0 md:border-r">
          <ul className="flex gap-1 p-2 md:flex-col">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  aria-current={section === s.id ? "page" : undefined}
                  className={`w-full whitespace-nowrap rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover ${section === s.id ? "bg-hover font-medium" : "text-muted"}`}
                  onClick={() => setSection(s.id)}
                >
                  {s.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-2xl space-y-8 px-5 py-6">
            {section === "general" && (
              <>
                <section className="space-y-3">
                  <h2 className="section-title">Instrucciones personalizadas</h2>
                  <label className="field">
                    <span>Lo que Yarbis debe saber de ti o como quieres que responda</span>
                    <textarea
                      className="input"
                      rows={5}
                      aria-label="Instrucciones personalizadas"
                      placeholder="Ej.: Responde en español, breve y con ejemplos. Trabajo con Python y React."
                      value={settings.custom_instructions}
                      onChange={(e) => update({ custom_instructions: e.target.value })}
                    />
                  </label>
                </section>
                <section className="space-y-3">
                  <h2 className="section-title">Trabajo</h2>
                  <label className="field">
                    <span>Carpeta de trabajo</span>
                    <input className="input" aria-label="Carpeta de trabajo" value={settings.workspace ?? ""} onChange={(e) => update({ workspace: e.target.value || null })} />
                  </label>
                  <label className="field">
                    <span>Pasos maximos por respuesta (herramientas encadenadas)</span>
                    <input
                      type="number"
                      min={1}
                      max={200}
                      className="input w-32"
                      aria-label="Pasos maximos"
                      value={settings.max_turns}
                      onChange={(e) => update({ max_turns: Math.max(1, Number(e.target.value) || 1) })}
                    />
                  </label>
                </section>
                {isDesktop() && <DesktopSection api={api} />}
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
                  <label className="flex items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-1" defaultChecked={autoUpdate()} onChange={(e) => setAutoUpdate(e.target.checked)} />
                    <span>
                      Actualizar automaticamente
                      <span className="block text-xs text-muted">
                        Busca cada 30 minutos. Con la ventana cerrada (Yarbis en la bandeja) instala la version nueva sola y
                        sin cortar ninguna tarea; si la tienes abierta, te avisa.
                      </span>
                    </span>
                  </label>
                </section>
              </>
            )}

            {section === "appearance" && (
              <AppearanceSection
                customIcon={customIcon}
                onCustomIcon={setCustomIcon}
                currentIconUrl={iconVersion !== null ? api.appIconUrl(512, iconVersion) : null}
                value={settings.appearance}
                onChange={(appearance) => {
                  update({ appearance });
                  applyAppearance(appearance, { persist: false });
                }}
              />
            )}

            {section === "models" && (
              <>
                <section className="space-y-3">
                  <h2 className="section-title">Modelo por defecto</h2>
                  <p className="text-xs text-muted">
                    Lo usan las conversaciones nuevas. Cada conversacion puede elegir otro desde su cabecera.
                  </p>
                  <ModelPicker
                    api={api}
                    label="Modelo por defecto"
                    value={provider ? { provider: provider.id, model: provider.default_model } : null}
                    onChange={(choice) => setDefaultModel(choice.provider, choice.model)}
                  />
                </section>
                <ProvidersSection
                  api={api}
                  providers={settings.providers}
                  defaultProvider={settings.default_provider}
                  onChange={(providers: ProviderSettings[]) => update({ providers })}
                  secretDrafts={secretDrafts}
                  setSecretDraft={(name, value) => setSecretDrafts({ ...secretDrafts, [name]: value })}
                />
              </>
            )}

            {section === "keys" && (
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
            )}

            {section === "permissions" && (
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
            )}

            {section === "extensions" && <ExtensionsSection api={api} settings={settings} update={update} />}
            {section === "memory" && <MemorySection api={api} settings={settings} update={update} />}
            {section === "forge" && <ForgeSection api={api} />}
            {section === "proactive" && <ProactiveSection api={api} settings={settings} update={update} />}
            {section === "mobile" && <RemoteSection api={api} settings={settings} update={update} />}
            {section === "advanced" && <LegacyImportSection api={api} />}
          </div>
        </div>
      </div>
      <footer className="flex items-center gap-3 border-t border-border px-5 py-3">
        <button type="button" className="btn-primary" onClick={() => void save()}>
          Guardar
        </button>
        {dirty && !status && <span className="text-sm text-warn">Cambios sin guardar</span>}
        {status && <span className="text-sm text-muted">{status}</span>}
      </footer>
    </div>
  );
}
