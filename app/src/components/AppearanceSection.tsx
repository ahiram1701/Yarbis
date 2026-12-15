import { Check, ImagePlus, TriangleAlert, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Settings } from "../api/types";
import { ACCENT_SWATCHES, accentContrast, DEFAULT_APPEARANCE, HOLO_PALETTES, PRESETS, resolvedAccent, type Appearance, type HoloHue } from "../lib/appearance";
import { motionNeedsPermission, requestMotionPermission } from "../lib/motion";
import type { ChatItem } from "../lib/chat-state";
import { MessageView } from "./MessageView";
import { APP_ICON_CHOICES, ICON_PX, orbColors, orbPreview, renderAppIcon } from "../lib/app-icon";
import { orbDataUrl } from "../lib/orb";
import { fitImage, shrinkImage } from "../lib/images";
import { feedback } from "../lib/sounds";
import { Avatar } from "./Avatar";
import { LIVE_LABELS, LIVE_STYLES, LiveAvatar } from "./LiveAvatar";
import { AvatarCropper } from "./AvatarCropper";

type AppearanceValue = Settings["appearance"];
const EMOJIS = ["🤖", "🦊", "🐙", "🦉", "🐱", "🐶", "🐼", "🦁", "🐸", "🐧", "🦄", "🐉", "👾", "👽", "🧙", "🥷", "🌟", "🧠", "⚡", "🔥", "🌿", "🌙", "🚀", "💎"];
const AVATAR_BGS = ["#0e7490", "#4f46e5", "#7c3aed", "#be185d", "#b45309", "#15803d", "#334155", "#f1f5f9"];
const AVATAR_PX = 128;

const HOLO_HUES: { value: HoloHue; label: string; color: string }[] = [
  { value: "cian", label: "Cian", color: "#3ee6ff" },
  { value: "ambar", label: "Ámbar", color: HOLO_PALETTES.ambar.dark.accent },
  { value: "verde", label: "Verde", color: HOLO_PALETTES.verde.dark.accent },
  { value: "rojo", label: "Rojo", color: HOLO_PALETTES.rojo.dark.accent },
];

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="field">
      <span>{label}</span>
      <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1 rounded-lg border border-border p-1">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={value === o.value}
            className={`rounded-md px-3 py-1 text-sm ${value === o.value ? "bg-accent text-on-accent" : "hover:bg-hover"}`}
            onClick={() => onChange(o.value)}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * Apariencia. Los cambios se ven al momento (vista previa); se quedan al pulsar
 * Guardar y se deshacen si cierras Ajustes sin guardar (ver SettingsPanel).
 */
/** Vista previa del icono de la app: grande y a tamaño de bandeja. */
function IconPreview({ look, custom, currentUrl }: { look: Appearance; custom: string | null; currentUrl: string | null }) {
  const [src, setSrc] = useState<string | null>(null);
  const choice = look.app_icon;
  useEffect(() => {
    if (choice !== "avatar" && choice !== "custom") return setSrc(orbPreview(choice, look, 96));
    if (choice === "custom" && !custom) return setSrc(currentUrl);
    let url: string | null = null;
    let alive = true;
    renderAppIcon(look, custom)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (alive) setSrc(url);
      })
      .catch(() => alive && setSrc(null));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [look, choice, custom, currentUrl]);
  if (!src) return <span className="grid size-24 place-items-center rounded-2xl border border-dashed border-border text-xs text-muted">Sin imagen</span>;
  const small = choice !== "avatar" && choice !== "custom" ? orbPreview(choice, look, 32) : src;
  return (
    <div className="flex items-end gap-3" data-testid="app-icon-preview">
      <img src={src} alt="Vista previa del icono" className="size-24" />
      <img src={small} alt="" aria-hidden className="size-8" />
      <img src={choice !== "avatar" && choice !== "custom" ? orbPreview(choice, look, 16) : src} alt="" aria-hidden className="size-4" />
    </div>
  );
}

const SAMPLE: ChatItem[] = [
  { kind: "user", key: "p1", text: "¿Me resumes la reunión de hoy?" },
  {
    kind: "assistant",
    key: "p2",
    text: "Claro. **Tres puntos clave:**\n\n1. Lanzamiento el viernes.\n2. Falta revisar `config.json`.\n3. Próxima reunión, el lunes.",
    thinking: "",
    tools: [],
    streaming: false,
  },
];

/** Mini chat con la apariencia que se esta eligiendo (los cambios se aplican al momento). */
function LivePreview() {
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-bg" data-testid="appearance-preview" aria-label="Vista previa" role="img">
      <div className="flex items-center gap-2 border-b border-border bg-sidebar px-3 py-2 text-xs text-muted">
        <Avatar size={16} live /> Vista previa
      </div>
      <div className="relative">
      <div className="chat-backdrop" aria-hidden />
      <div className="chat-surface pointer-events-none relative space-y-3 p-4 text-sm">
        {SAMPLE.map((item, i) => (
          <MessageView key={item.key} item={item} showIdentity={i === 1} />
        ))}
        <div className="flex items-center gap-2 pt-1">
          <span className="btn-primary">Botón</span>
          <span className="btn">Secundario</span>
          <span className="text-accent underline">enlace</span>
        </div>
      </div>
      </div>
    </div>
  );
}

export function AppearanceSection({
  value,
  onChange,
  customIcon = null,
  onCustomIcon,
  currentIconUrl = null,
}: {
  value: AppearanceValue;
  onChange: (v: AppearanceValue) => void;
  /** Imagen propia elegida y aun sin guardar. */
  customIcon?: string | null;
  onCustomIcon?: (dataUrl: string) => void;
  /** Icono propio ya guardado en el motor (para la vista previa). */
  currentIconUrl?: string | null;
}) {
  const file = useRef<HTMLInputElement>(null);
  const iconFile = useRef<HTMLInputElement>(null);
  const background = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<Appearance>) => onChange({ ...value, ...patch } as AppearanceValue);
  const accent = resolvedAccent(value);

  const [cropping, setCropping] = useState<File | null>(null);
  const upload = (picked: File | undefined) => {
    if (!picked) return;
    setError(null);
    setCropping(picked);
  };

  const lowContrast = accentContrast(value as Appearance) < 3;

  return (
    <>
      <div className="-mx-1 bg-bg/95 px-1 pb-2 backdrop-blur lg:sticky lg:top-0 lg:z-10">
        <LivePreview />
      </div>
      <section className="space-y-3">
        <h2 className="section-title">Tema</h2>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Tema de colores">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              role="radio"
              aria-checked={value.preset === p.id}
              aria-label={p.label}
              className={`overflow-hidden rounded-lg border text-left ${value.preset === p.id ? "border-accent ring-2 ring-accent/40" : "border-border"}`}
              onClick={() => set({ preset: p.id, accent: null })}
            >
              <div className={`relative flex h-14 ${p.id === "holo" ? "holo-thumb" : ""}`} aria-hidden>
                {[p.light, p.dark].map((c, i) => (
                  <span key={i} className="flex w-1/2" style={{ background: c.bg }}>
                    <span className="w-1/4" style={{ background: c.sidebar }} />
                    <span className="flex flex-1 flex-col justify-end gap-1 p-1.5">
                      <span className="ml-auto h-1.5 w-2/3 rounded-full" style={{ background: c.user }} />
                      <span className="h-1.5 w-4/5 rounded-full" style={{ background: c.muted, opacity: 0.5 }} />
                      <span className="h-1.5 w-1/3 rounded-full" style={{ background: c.accent }} />
                    </span>
                  </span>
                ))}
              </div>
              <div className="flex items-center justify-between px-2 py-1 text-sm">
                {p.label}
                {value.preset === p.id && <Check className="size-4 text-accent" />}
              </div>
            </button>
          ))}
        </div>
        {value.preset === "holo" && (
          <div className="space-y-3 rounded-lg border border-border p-3" data-testid="holo-options">
            <p className="text-xs text-muted">
              Holograma: fondo con red de nodos, rejilla y escaneo; {value.assistant_name} con anillos que giran (más rápido al
              pensar). Mejor en modo oscuro.
            </p>
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>
                Animación de arranque
                <span className="block text-xs text-muted">Una secuencia corta al abrir la app (una vez por sesión).</span>
              </span>
              <input type="checkbox" role="switch" className="switch" aria-label="Animación de arranque" checked={value.boot_animation} onChange={(e) => set({ boot_animation: e.target.checked })} />
            </label>
            <div className="field">
              <span>Tono</span>
              <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Tono del holograma">
                {HOLO_HUES.map((h) => (
                  <button
                    key={h.value}
                    type="button"
                    role="radio"
                    aria-checked={value.holo_hue === h.value}
                    className={`flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm pointer-coarse:py-2 ${value.holo_hue === h.value ? "border-accent bg-hover" : "border-border hover:bg-hover"}`}
                    onClick={() => set({ holo_hue: h.value, accent: null })}
                  >
                    <span className="size-3.5 rounded-full" style={{ background: h.color, boxShadow: `0 0 8px ${h.color}` }} />
                    {h.label}
                  </button>
                ))}
              </div>
            </div>
            <Choice
              label="Intensidad"
              value={value.holo_intensity}
              options={[
                { value: "baja", label: "Baja" },
                { value: "media", label: "Media" },
                { value: "alta", label: "Alta" },
              ]}
              onChange={(holo_intensity) => set({ holo_intensity })}
            />
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>
                Movimiento al inclinar el celular
                <span className="block text-xs text-muted">El fondo se desplaza un poco, como un holograma de verdad.</span>
              </span>
              <input
                type="checkbox"
                role="switch"
                className="switch"
                aria-label="Movimiento al inclinar el celular"
                checked={value.holo_motion}
                onChange={(e) => {
                  set({ holo_motion: e.target.checked });
                  // iPhone pide permiso para leer el giroscopio, y solo desde un toque.
                  if (e.target.checked && motionNeedsPermission()) void requestMotionPermission();
                }}
              />
            </label>
            {value.holo_motion && motionNeedsPermission() && (
              <button type="button" className="btn text-xs" onClick={() => void requestMotionPermission()}>
                Permitir el movimiento en este iPhone
              </button>
            )}
          </div>
        )}
        <div className="space-y-2">
          <Choice
            label="Respuesta al enviar y recibir"
            value={value.ui_feedback}
            options={[
              { value: "off", label: "Nada" },
              { value: "sound", label: "Sonido" },
              { value: "sound_always", label: "Sonido siempre" },
              { value: "haptic", label: "Vibración" },
              { value: "both", label: "Sonido y vibración" },
            ]}
            onChange={(ui_feedback) => set({ ui_feedback })}
          />
          <div className="flex items-start justify-between gap-3">
            <p className="text-xs text-muted">
              {value.ui_feedback === "sound_always"
                ? "Suena aunque el iPhone esté en silencio o vibrar."
                : value.ui_feedback === "haptic" || value.ui_feedback === "both"
                  ? "En iPhone la vibración necesita iOS 18 o posterior."
                  : "En iPhone, «Sonido» respeta el modo silencio; «Sonido siempre» no."}
            </p>
            <button type="button" className="btn shrink-0 px-2 py-1 text-xs" disabled={value.ui_feedback === "off"} onClick={() => feedback("done", { force: value.ui_feedback })}>
              Probar
            </button>
          </div>
        </div>
        <Choice
          label="Modo"
          value={value.theme}
          options={[
            { value: "system", label: "Como el sistema" },
            { value: "light", label: "Claro" },
            { value: "dark", label: "Oscuro" },
            { value: "schedule", label: "Por horario" },
          ]}
          onChange={(theme) => set({ theme })}
        />
        {value.theme === "schedule" && (
          <div className="flex flex-wrap gap-3">
            <label className="field">
              <span>Claro desde</span>
              <input type="time" className="input w-32" aria-label="Claro desde" value={value.theme_light_from} onChange={(e) => e.target.value && set({ theme_light_from: e.target.value })} />
            </label>
            <label className="field">
              <span>Oscuro desde</span>
              <input type="time" className="input w-32" aria-label="Oscuro desde" value={value.theme_dark_from} onChange={(e) => e.target.value && set({ theme_dark_from: e.target.value })} />
            </label>
          </div>
        )}
        <div className="field">
          <span>Color de acento</span>
          <div className="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Color de acento">
            {ACCENT_SWATCHES.map((c) => (
              <button
                key={c}
                type="button"
                role="radio"
                aria-checked={value.accent === c}
                aria-label={`Acento ${c}`}
                className={`size-7 rounded-full border-2 ${value.accent === c ? "border-fg" : "border-transparent"}`}
                style={{ background: c }}
                onClick={() => set({ accent: c })}
              />
            ))}
            <label className="flex items-center gap-1 text-sm text-muted">
              <input type="color" aria-label="Acento personalizado" value={accent} onChange={(e) => set({ accent: e.target.value })} className="size-7 cursor-pointer rounded border-0 bg-transparent p-0" />
              Otro
            </label>
            {value.accent && (
              <button type="button" className="text-sm text-muted hover:underline" onClick={() => set({ accent: null })}>
                Usar el del tema
              </button>
            )}
          </div>
          {value.preset === "alto-contraste" && <span className="text-xs text-muted">El tema de alto contraste usa su propio acento.</span>}
          {lowContrast && value.preset !== "alto-contraste" && (
            <span className="flex items-center gap-1 text-xs text-warn" role="status">
              <TriangleAlert className="size-3.5" /> Este acento contrasta poco con el fondo: enlaces e iconos pueden leerse mal.
            </span>
          )}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Chat</h2>
        <Choice
          label="Mensajes"
          value={value.message_style}
          options={[
            { value: "bubbles", label: "Burbujas" },
            { value: "document", label: "Documento" },
          ]}
          onChange={(message_style) => set({ message_style })}
        />
        <Choice
          label="Fondo"
          value={value.chat_background}
          options={[
            { value: "plain", label: "Liso" },
            { value: "gradient", label: "Degradado" },
            { value: "dots", label: "Puntos" },
            { value: "image", label: "Imagen" },
          ]}
          onChange={(chat_background) => (chat_background === "image" && !value.chat_background_image ? background.current?.click() : set({ chat_background }))}
        />
        <input
          ref={background}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          aria-label="Imagen de fondo"
          className="hidden"
          onChange={async (e) => {
            const picked = e.target.files?.[0];
            e.target.value = "";
            if (!picked) return;
            try {
              set({ chat_background_image: await fitImage(picked), chat_background: "image" });
              setError(null);
            } catch (err) {
              setError(String(err instanceof Error ? err.message : err));
            }
          }}
        />
        {value.chat_background === "image" && value.chat_background_image && (
          <div className="flex flex-wrap items-end gap-4 rounded-lg border border-border p-3">
            <img src={value.chat_background_image} alt="Fondo elegido" className="h-16 w-24 rounded-md object-cover" />
            <label className="field min-w-36 flex-1">
              <span>Desenfoque: {value.chat_background_blur} px</span>
              <input type="range" aria-label="Desenfoque del fondo" min={0} max={20} value={value.chat_background_blur} onChange={(e) => set({ chat_background_blur: Number(e.target.value) })} />
            </label>
            <label className="field min-w-36 flex-1">
              <span>Velo (para leer mejor): {value.chat_background_dim}%</span>
              <input type="range" aria-label="Velo del fondo" min={0} max={85} step={5} value={value.chat_background_dim} onChange={(e) => set({ chat_background_dim: Number(e.target.value) })} />
            </label>
            <div className="flex gap-1">
              <button type="button" className="btn flex items-center gap-1 text-xs" onClick={() => background.current?.click()}>
                <ImagePlus className="size-4" /> Cambiar
              </button>
              <button type="button" className="btn flex items-center gap-1 text-xs" onClick={() => set({ chat_background_image: "", chat_background: "plain" })}>
                <X className="size-4" /> Quitar
              </button>
            </div>
          </div>
        )}
        <Choice
          label="Esquinas"
          value={value.corners}
          options={[
            { value: "square", label: "Rectas" },
            { value: "normal", label: "Suaves" },
            { value: "round", label: "Redondeadas" },
          ]}
          onChange={(corners) => set({ corners })}
        />
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Texto y espacio</h2>
        <Choice
          label="Tipo de letra"
          value={value.font}
          options={[
            { value: "system", label: "Sistema" },
            { value: "rounded", label: "Redondeada" },
            { value: "serif", label: "Serif" },
            { value: "mono", label: "Monoespaciada" },
          ]}
          onChange={(font) => set({ font })}
        />
        <label className="field">
          <span>Tamaño del texto: {Math.round(value.font_scale * 100)}%</span>
          <input
            type="range"
            aria-label="Tamaño del texto"
            min={0.85}
            max={1.3}
            step={0.05}
            value={value.font_scale}
            onChange={(e) => set({ font_scale: Number(e.target.value) })}
          />
        </label>
        <Choice
          label="Densidad"
          value={value.density}
          options={[
            { value: "comfortable", label: "Comoda" },
            { value: "compact", label: "Compacta" },
          ]}
          onChange={(density) => set({ density })}
        />
        <Choice
          label="Ancho del chat"
          value={value.chat_width}
          options={[
            { value: "narrow", label: "Estrecho" },
            { value: "normal", label: "Normal" },
            { value: "wide", label: "Ancho" },
          ]}
          onChange={(chat_width) => set({ chat_width })}
        />
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Barra lateral y movimiento</h2>
        <Choice
          label="Ancho de la barra lateral (escritorio)"
          value={value.sidebar_width}
          options={[
            { value: "narrow", label: "Estrecha" },
            { value: "normal", label: "Normal" },
            { value: "wide", label: "Ancha" },
          ]}
          onChange={(sidebar_width) => set({ sidebar_width })}
        />
        <label className="flex items-center justify-between gap-3 text-sm">
          <span>
            Vista previa del último mensaje
            <span className="block text-xs text-muted">Una segunda línea bajo cada conversación (no en densidad compacta).</span>
          </span>
          <input type="checkbox" role="switch" className="switch" aria-label="Vista previa del último mensaje" checked={value.show_previews} onChange={(e) => set({ show_previews: e.target.checked })} />
        </label>
        <Choice
          label="Animaciones"
          value={value.animations}
          options={[
            { value: "full", label: "Completas" },
            { value: "subtle", label: "Sutiles" },
            { value: "off", label: "Ninguna" },
          ]}
          onChange={(animations) => set({ animations })}
        />
        <p className="text-xs text-muted">
          Con animaciones, {value.assistant_name} respira en reposo, late mientras piensa y destella al terminar. Si tu sistema
          pide reducir el movimiento, se respeta siempre.
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Tu asistente</h2>
        <label className="field">
          <span>Nombre (también lo usa para presentarse)</span>
          <input
            className="input"
            aria-label="Nombre del asistente"
            maxLength={40}
            value={value.assistant_name}
            onChange={(e) => set({ assistant_name: e.target.value })}
          />
        </label>
        <div className="field">
          <span>Avatar</span>
          <div className="flex flex-wrap items-center gap-2">
            <span className="grid min-h-16 min-w-16 place-items-center" data-testid="avatar-preview">
              <Avatar size={56} live />
            </span>
            <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Avatar">
              <span className="w-full text-xs text-muted">Vivos (animados)</span>
              {LIVE_STYLES.map((style) => {
                const id = `live:${style}`;
                const on = value.assistant_avatar === id;
                return (
                  <button
                    key={style}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    aria-label={`Avatar vivo ${LIVE_LABELS[style]}`}
                    title={LIVE_LABELS[style]}
                    className={`flex flex-col items-center gap-1 rounded-lg p-1.5 text-[11px] hover:bg-hover ${on ? "bg-hover ring-2 ring-accent/60" : ""}`}
                    onClick={() => set({ assistant_avatar: id })}
                  >
                    <span className="avatar-face size-10 rounded-[var(--avatar-radius)]">
                      <LiveAvatar style={style} size={40} state={on ? "speaking" : "idle"} />
                    </span>
                    {LIVE_LABELS[style]}
                  </button>
                );
              })}
              <span className="mt-1 w-full text-xs text-muted">Logo y emojis</span>
              <button
                type="button"
                role="radio"
                aria-checked={!value.assistant_avatar}
                aria-label="Avatar logo"
                className={`grid size-8 place-items-center rounded-md hover:bg-hover ${!value.assistant_avatar ? "bg-hover ring-2 ring-accent/50" : ""}`}
                onClick={() => set({ assistant_avatar: "" })}
              >
                <img src={orbDataUrl(24, orbColors("accent", value as Appearance), { full: true })} alt="" className="size-6 rounded-[var(--avatar-radius)]" />
              </button>
              {EMOJIS.map((e) => (
                <button
                  key={e}
                  type="button"
                  role="radio"
                  aria-checked={value.assistant_avatar === e}
                  aria-label={`Avatar ${e}`}
                  className={`grid size-8 place-items-center rounded-md text-lg hover:bg-hover ${value.assistant_avatar === e ? "bg-hover ring-2 ring-accent/50" : ""}`}
                  onClick={() => set({ assistant_avatar: e })}
                >
                  {e}
                </button>
              ))}
            </div>
            <button type="button" className="btn flex items-center gap-1 text-xs" onClick={() => file.current?.click()}>
              <Upload className="size-4" /> Subir imagen
            </button>
            <input
              ref={file}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              aria-label="Imagen de avatar"
              className="hidden"
              onChange={(e) => {
                upload(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </div>
          {value.assistant_avatar && !value.assistant_avatar.startsWith("data:") && !value.assistant_avatar.startsWith("live:") && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="Fondo del emoji">
              <span className="mr-1 text-xs text-muted">Fondo</span>
              <button type="button" role="radio" aria-checked={!value.avatar_bg} className="btn px-2 py-0.5 text-xs" onClick={() => set({ avatar_bg: null })}>
                Sin fondo
              </button>
              {AVATAR_BGS.map((c) => (
                <button
                  key={c}
                  type="button"
                  role="radio"
                  aria-checked={value.avatar_bg === c}
                  aria-label={`Fondo ${c}`}
                  className={`size-6 rounded-full border border-border ${value.avatar_bg === c ? "ring-2 ring-accent ring-offset-1 ring-offset-panel" : ""}`}
                  style={{ background: c }}
                  onClick={() => set({ avatar_bg: c })}
                />
              ))}
            </div>
          )}
          {cropping && (
            <AvatarCropper
              file={cropping}
              px={AVATAR_PX}
              onCancel={() => setCropping(null)}
              onDone={(url) => {
                setCropping(null);
                set({ assistant_avatar: url });
              }}
            />
          )}
          {error && <span className="text-sm text-danger">{error}</span>}
        </div>
        <Choice
          label="Forma del avatar"
          value={value.avatar_shape}
          options={[
            { value: "circle", label: "Círculo" },
            { value: "rounded", label: "Redondeado" },
            { value: "square", label: "Cuadrado" },
          ]}
          onChange={(avatar_shape) => set({ avatar_shape })}
        />
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Icono de la app</h2>
        <div className="flex flex-wrap items-start gap-4">
          <IconPreview look={value as Appearance} custom={customIcon} currentUrl={currentIconUrl} />
          <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Icono de la app">
            {APP_ICON_CHOICES.map((o) => (
              <button
                key={o.value}
                type="button"
                role="radio"
                aria-checked={value.app_icon === o.value}
                className={`rounded-md px-3 py-1 text-sm ${value.app_icon === o.value ? "bg-accent text-on-accent" : "border border-border hover:bg-hover"}`}
                onClick={() => (o.value === "custom" && !customIcon && !currentIconUrl ? iconFile.current?.click() : set({ app_icon: o.value }))}
              >
                {o.label}
              </button>
            ))}
            {value.app_icon === "custom" && (
              <button type="button" className="btn flex items-center gap-1 text-xs" onClick={() => iconFile.current?.click()}>
                <Upload className="size-4" /> Cambiar imagen
              </button>
            )}
            <input
              ref={iconFile}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              aria-label="Imagen del icono"
              className="hidden"
              onChange={async (e) => {
                const picked = e.target.files?.[0];
                e.target.value = "";
                if (!picked) return;
                try {
                  onCustomIcon?.(await shrinkImage(picked, ICON_PX, "image/png"));
                  set({ app_icon: "custom" });
                  setError(null);
                } catch (err) {
                  setError(String(err instanceof Error ? err.message : err));
                }
              }}
            />
          </div>
        </div>
        <p className="text-xs text-muted">
          Cambia la ventana, la barra de tareas, la bandeja y la app del celular. Los accesos directos del instalador y el
          Dock de macOS conservan el orbe; en el celular puede tardar en actualizarse (o reinstala la app).
        </p>
      </section>

      <section>
        <button type="button" className="text-sm text-muted hover:underline" onClick={() => onChange({ ...DEFAULT_APPEARANCE } as AppearanceValue)}>
          Restablecer la apariencia
        </button>
      </section>
    </>
  );
}
