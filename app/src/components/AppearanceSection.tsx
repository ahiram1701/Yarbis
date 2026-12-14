import { Check, TriangleAlert, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Settings } from "../api/types";
import { ACCENT_SWATCHES, accentContrast, DEFAULT_APPEARANCE, PRESETS, type Appearance } from "../lib/appearance";
import type { ChatItem } from "../lib/chat-state";
import { MessageView } from "./MessageView";
import { APP_ICON_CHOICES, ICON_PX, orbPreview, renderAppIcon } from "../lib/app-icon";
import { shrinkImage } from "../lib/images";
import { Avatar } from "./Avatar";

type AppearanceValue = Settings["appearance"];
const EMOJIS = ["🤖", "🦊", "🐙", "🦉", "🐱", "🌟", "🧠", "⚡", "🌿", "🚀"];
const AVATAR_PX = 128;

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
        <span className="size-2 rounded-full bg-accent" /> Vista previa
      </div>
      <div className="chat-surface pointer-events-none space-y-3 p-4 text-sm">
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
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<Appearance>) => onChange({ ...value, ...patch } as AppearanceValue);
  const accent = value.accent ?? PRESETS.find((p) => p.id === value.preset)?.light.accent ?? "#0891b2";

  const upload = async (picked: File | undefined) => {
    if (!picked) return;
    try {
      set({ assistant_avatar: await shrinkImage(picked, AVATAR_PX) });
      setError(null);
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    }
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
              <div className="flex h-12">
                <span className="w-1/3" style={{ background: p.light.sidebar }} />
                <span className="flex w-1/3 items-end p-1" style={{ background: p.light.bg }}>
                  <span className="h-2 w-full rounded" style={{ background: p.light.accent }} />
                </span>
                <span className="w-1/3" style={{ background: p.dark.bg }} />
              </div>
              <div className="flex items-center justify-between px-2 py-1 text-sm">
                {p.label}
                {value.preset === p.id && <Check className="size-4 text-accent" />}
              </div>
            </button>
          ))}
        </div>
        <Choice
          label="Modo"
          value={value.theme}
          options={[
            { value: "system", label: "Como el sistema" },
            { value: "light", label: "Claro" },
            { value: "dark", label: "Oscuro" },
          ]}
          onChange={(theme) => set({ theme })}
        />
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
          ]}
          onChange={(chat_background) => set({ chat_background })}
        />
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
            <span className="grid size-12 place-items-center rounded-full border border-border">
              <Avatar size={40} />
            </span>
            <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Avatar">
              <button type="button" role="radio" aria-checked={!value.assistant_avatar} className="btn px-2 py-1 text-xs" onClick={() => set({ assistant_avatar: "" })}>
                Logo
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
            <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" aria-label="Imagen de avatar" className="hidden" onChange={(e) => void upload(e.target.files?.[0])} />
          </div>
          {error && <span className="text-sm text-danger">{error}</span>}
        </div>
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
