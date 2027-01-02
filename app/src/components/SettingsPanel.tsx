import {
  AudioLines,
  Image as ImageIcon,
  Globe,
  Bell,
  BrainCircuit,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Hammer,
  KeyRound,
  Palette,
  Puzzle,
  Search,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Smartphone,
  Wrench,
  X,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ProviderSettings, Settings, SettingsView } from "../api/types";
import { iconKey, renderAppIcon, syncAppIcon } from "../lib/app-icon";
import { applyAppearance, type Appearance } from "../lib/appearance";
import { normalize as fold } from "../lib/dates";
import { isDesktop } from "../lib/desktop";
import { AppearanceSection } from "./AppearanceSection";
import { AutomationsSection } from "./AutomationsSection";
import { DesktopSection, ensureStartsWithSystem } from "./DesktopSection";
import { ExtensionsSection } from "./ExtensionsSection";
import { ForgeSection } from "./ForgeSection";
import { LegacyImportSection } from "./LegacyImportSection";
import { MemorySection } from "./MemorySection";
import { NotificationsSection } from "./NotificationsSection";
import { PermissionsSection } from "./PermissionsSection";
import { ModelPicker } from "./ModelPicker";
import { ProactiveSection } from "./ProactiveSection";
import { ProvidersSection } from "./ProvidersSection";
import { RemoteSection } from "./RemoteSection";
import { VoiceSection } from "./VoiceSection";
import { ImageSection } from "./ImageSection";
import { WebSection } from "./WebSection";
import { autoUpdate, RemoteUpdateSection, setAutoUpdate, setUpdateChannel, updateChannel } from "./UpdateBanner";

type Group = "Personal" | "Asistente" | "Sistema";
const SECTIONS = [
  { id: "general", label: "General", group: "Personal", icon: SlidersHorizontal, keywords: "instrucciones carpeta trabajo pasos inicio actualizaciones" },
  { id: "appearance", label: "Apariencia", group: "Personal", icon: Palette, keywords: "tema color acento fuente letra fondo imagen esquinas animaciones avatar nombre icono oscuro claro barra lateral" },
  { id: "notifications", label: "Notificaciones", group: "Personal", icon: Bell, keywords: "avisos push silencio escritorio movil" },
  { id: "models", label: "Modelos", group: "Asistente", icon: Cpu, keywords: "proveedor ollama puter modelo por defecto" },
  { id: "keys", label: "Claves", group: "Asistente", icon: KeyRound, keywords: "api key token secreto" },
  { id: "web", label: "Búsqueda web", group: "Asistente", icon: Globe, keywords: "internet buscar fuentes citas investigar tavily brave searxng deep research" },
  { id: "images", label: "Imágenes", group: "Asistente", icon: ImageIcon, keywords: "generar dibujar comfyui dall-e gpt-image puter foto" },
  { id: "voice", label: "Voz", group: "Asistente", icon: AudioLines, keywords: "microfono hablar dictado whisper piper escuchar leer en voz alta" },
  { id: "memory", label: "Memoria", group: "Asistente", icon: BrainCircuit, keywords: "recuerdos embeddings olvidar" },
  { id: "permissions", label: "Permisos", group: "Asistente", icon: ShieldCheck, keywords: "reglas permitir denegar preguntar modo seguridad" },
  { id: "proactive", label: "Proactivo y Telegram", group: "Asistente", icon: Send, keywords: "tareas programadas telegram bot" },
  { id: "automations", label: "Automatizaciones", group: "Asistente", icon: Zap, keywords: "eventos reglas webhook carpeta vigilar precio avisar cuando disparador" },
  { id: "extensions", label: "Extensiones", group: "Sistema", icon: Puzzle, keywords: "mcp plugins skills servidores" },
  { id: "forge", label: "Forja", group: "Sistema", icon: Hammer, keywords: "herramientas crear aprobar" },
  { id: "mobile", label: "Móvil", group: "Sistema", icon: Smartphone, keywords: "emparejar qr telefono remoto" },
  { id: "advanced", label: "Avanzado", group: "Sistema", icon: Wrench, keywords: "importar legado registro diagnostico" },
] as const satisfies readonly { id: string; label: string; group: Group; icon: LucideIcon; keywords: string }[];
export type SettingsSectionId = (typeof SECTIONS)[number]["id"];
const GROUPS: Group[] = ["Personal", "Asistente", "Sistema"];

export function SettingsPanel({
  api,
  onClose,
  onSaved,
  initialSection = "general",
  onOpenConversation,
}: {
  api: ApiClient;
  onClose: () => void;
  onSaved: () => void;
  /** Abrir una conversacion (p. ej. la de un seguimiento) cerrando los ajustes. */
  onOpenConversation?: (id: string) => void;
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
  // Movil: primero la lista de secciones; al elegir una, su pantalla con «‹ Ajustes».
  const [browsing, setBrowsing] = useState(initialSection === "general");
  const [search, setSearch] = useState("");
  const visible = useMemo(() => {
    const q = fold(search.trim());
    return q ? SECTIONS.filter((s) => fold(`${s.label} ${s.keywords}`).includes(q)) : SECTIONS;
  }, [search]);
  const current = SECTIONS.find((s) => s.id === section) ?? SECTIONS[0];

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

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-1 border-b border-border py-2.5 pl-12 pr-3 md:px-5 md:py-3">
        {!browsing && (
          <button type="button" className="btn -ml-1 flex items-center gap-0.5 border-0 px-1.5 md:hidden" onClick={() => setBrowsing(true)}>
            <ChevronLeft className="size-4" /> Ajustes
          </button>
        )}
        <h1 className={`font-medium ${browsing ? "" : "max-md:sr-only"}`}>Ajustes</h1>
        {!browsing && <span className="font-medium md:hidden">· {current.label}</span>}
        <button type="button" aria-label="Cerrar ajustes" className="btn-icon ml-auto" onClick={onClose}>
          <X className="size-5" />
        </button>
      </header>
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <nav
          aria-label="Secciones de ajustes"
          className={`min-h-0 shrink-0 overflow-y-auto border-border md:flex md:w-56 md:flex-col md:border-r ${browsing ? "flex flex-1 flex-col md:flex-none" : "hidden"}`}
        >
          {/* El buscador queda fijo arriba aunque la lista de secciones se desplace. */}
          <div className="sticky top-0 z-10 bg-bg/95 p-2 backdrop-blur-sm">
            <label className="flex items-center gap-2 rounded-md border border-border bg-panel px-2.5 py-1.5 text-sm focus-within:border-accent">
              <Search className="size-4 shrink-0 text-muted" />
              <input
                type="search"
                aria-label="Buscar en ajustes"
                placeholder="Buscar ajuste…"
                className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
          </div>
          {GROUPS.map((group) => {
            const items = visible.filter((s) => s.group === group);
            if (!items.length) return null;
            return (
              <div key={group} className="px-2 pb-2">
                <h2 className="px-3 pb-1 pt-2 text-xs font-medium text-muted">{group}</h2>
                <ul className="space-y-0.5">
                  {items.map((s) => (
                    <li key={s.id}>
                      <button
                        type="button"
                        aria-current={section === s.id ? "page" : undefined}
                        className={`flex w-full items-center gap-2.5 rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover pointer-coarse:py-3 ${
                          section === s.id ? "md:bg-hover md:font-medium" : "md:text-muted"
                        }`}
                        onClick={() => {
                          setSection(s.id);
                          setBrowsing(false);
                        }}
                      >
                        <s.icon aria-hidden className="size-4 shrink-0 text-accent" />
                        {s.label}
                        <ChevronRight aria-hidden className="ml-auto size-4 text-muted md:hidden" />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
          {visible.length === 0 && <p className="px-5 py-4 text-sm text-muted">Ningún ajuste coincide.</p>}
          <p className="mt-auto px-5 py-3 text-xs text-muted" data-testid="app-version">
            Yarbis {__APP_VERSION__}
          </p>
        </nav>
        <div className={`min-h-0 flex-1 overflow-y-auto ${browsing ? "max-md:hidden" : ""}`}>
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
                    <span>Pasos máximos por respuesta (herramientas encadenadas)</span>
                    <input
                      type="number"
                      min={1}
                      max={200}
                      className="input w-32"
                      aria-label="Pasos máximos"
                      value={settings.max_turns}
                      onChange={(e) => update({ max_turns: Math.max(1, Number(e.target.value) || 1) })}
                    />
                  </label>
                </section>
                {isDesktop() && <DesktopSection api={api} />}
                <section className="space-y-3">
                  <h2 className="section-title">Actualizaciones</h2>
                  {isDesktop() ? (
                    <>
                      <RemoteUpdateSection api={api} desktop />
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
                          Actualizar automáticamente
                          <span className="block text-xs text-muted">
                            Busca cada 30 minutos. Con la ventana cerrada (Yarbis en la bandeja) instala la versión nueva sola y
                            sin cortar ninguna tarea; si la tienes abierta, te avisa.
                          </span>
                        </span>
                      </label>
                    </>
                  ) : (
                    <RemoteUpdateSection api={api} />
                  )}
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
                    Lo usan las conversaciones nuevas. Cada conversación puede elegir otro desde su cabecera.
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

            {section === "permissions" && <PermissionsSection settings={settings} update={update} />}
            {section === "notifications" && <NotificationsSection api={api} settings={settings} update={update} />}

            {section === "extensions" && <ExtensionsSection api={api} settings={settings} update={update} />}
            {section === "memory" && <MemorySection api={api} settings={settings} update={update} />}
            {section === "voice" && <VoiceSection api={api} settings={settings} update={update} />}
            {section === "images" && <ImageSection api={api} settings={settings} update={update} />}
            {section === "web" && <WebSection api={api} settings={settings} secrets={view.secrets} update={update} />}
            {section === "forge" && <ForgeSection api={api} />}
            {section === "proactive" && <ProactiveSection api={api} settings={settings} update={update} onOpenConversation={onOpenConversation} />}
            {section === "automations" && <AutomationsSection api={api} settings={settings} update={update} onOpenConversation={onOpenConversation} />}
            {section === "mobile" && <RemoteSection api={api} settings={settings} update={update} />}
            {section === "advanced" && <LegacyImportSection api={api} />}
          </div>
        </div>
      </div>
      <footer className={`flex items-center gap-3 border-t border-border px-5 py-3 pb-[calc(env(safe-area-inset-bottom,0px)+0.75rem)] md:pb-3 ${browsing ? "max-md:hidden" : ""}`}>
        <button type="button" className="btn-primary" onClick={() => void save()}>
          Guardar
        </button>
        {dirty && !status && <span className="text-sm text-warn">Cambios sin guardar</span>}
        {status && <span className="text-sm text-muted">{status}</span>}
      </footer>
    </div>
  );
}
