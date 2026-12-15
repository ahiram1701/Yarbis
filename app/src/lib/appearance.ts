/**
 * Personalizacion visual: temas completos, acento, tipografia, densidad e identidad.
 *
 * Todo se aplica con variables CSS en <html> (las mismas que usa Tailwind: --color-*,
 * --font-sans, --spacing), asi cada componente cambia sin tocar su codigo. Se guarda
 * una copia en localStorage para pintarla antes de conectar con el motor (sin destello).
 */

export type Theme = "system" | "light" | "dark" | "schedule";
export type PresetId = "oceano" | "yarbis" | "medianoche" | "bosque" | "lavanda" | "alto-contraste" | "oled" | "sepia" | "nord" | "rosa" | "holo";

export interface Appearance {
  defaults_version?: number;
  theme: Theme;
  /** Con tema "schedule": hora (HH:MM) a la que empieza el claro y el oscuro. */
  theme_light_from: string;
  theme_dark_from: string;
  preset: PresetId;
  accent: string | null;
  font: "system" | "serif" | "mono" | "rounded";
  font_scale: number;
  density: "comfortable" | "compact";
  chat_width: "narrow" | "normal" | "wide";
  corners: "square" | "normal" | "round";
  message_style: "bubbles" | "document";
  chat_background: "plain" | "gradient" | "dots" | "image";
  chat_background_image: string;
  chat_background_blur: number;
  chat_background_dim: number;
  sidebar_width: "narrow" | "normal" | "wide";
  show_previews: boolean;
  avatar_shape: "circle" | "rounded" | "square";
  /** Fondo del avatar emoji (#rrggbb) o null. */
  avatar_bg: string | null;
  animations: "full" | "subtle" | "off";
  /** Secuencia de arranque al abrir (solo con el tema Holograma). */
  boot_animation: boolean;
  /** Respuesta al enviar y recibir: sonido, sonido aunque este en silencio, vibracion o ambos. */
  ui_feedback: "off" | "sound" | "sound_always" | "haptic" | "both";
  /** Tono del tema Holograma. */
  holo_hue: HoloHue;
  /** Cuanto se mueve y brilla el fondo Holograma. */
  holo_intensity: "baja" | "media" | "alta";
  /** Holograma: paralaje al inclinar el celular. */
  holo_motion: boolean;
  assistant_name: string;
  assistant_avatar: string;
  app_icon: "orb" | "accent" | "dark" | "light" | "avatar" | "custom";
}

export const DEFAULT_APPEARANCE: Appearance = {
  defaults_version: 2,
  theme: "system",
  theme_light_from: "07:00",
  theme_dark_from: "20:00",
  preset: "oceano",
  accent: null,
  font: "system",
  font_scale: 1,
  density: "comfortable",
  chat_width: "normal",
  corners: "normal",
  message_style: "bubbles",
  chat_background: "plain",
  chat_background_image: "",
  chat_background_blur: 0,
  chat_background_dim: 55,
  sidebar_width: "normal",
  show_previews: true,
  avatar_shape: "circle",
  avatar_bg: null,
  animations: "full",
  boot_animation: true,
  ui_feedback: "off",
  holo_hue: "cian",
  holo_intensity: "media",
  holo_motion: true,
  assistant_name: "Yarbis",
  assistant_avatar: "",
  app_icon: "orb",
};

type Palette = Record<"bg" | "sidebar" | "panel" | "hover" | "border" | "code" | "user" | "fg" | "muted" | "accent", string>;

export interface Preset {
  id: PresetId;
  label: string;
  light: Palette;
  dark: Palette;
}

export const PRESETS: Preset[] = [
  {
    id: "oceano",
    label: "Océano",
    light: { bg: "#f2f7f9", sidebar: "#e3eef2", panel: "#ffffff", hover: "#d5e6ec", border: "#c6dbe3", code: "#eaf3f6", user: "#d9eaf0", fg: "#0f2129", muted: "#557079", accent: "#0891b2" },
    dark: { bg: "#0c171c", sidebar: "#091216", panel: "#122229", hover: "#1a2f37", border: "#223a44", code: "#0f1c22", user: "#1d3540", fg: "#e0eef2", muted: "#8fb0bb", accent: "#22a3c4" },
  },
  {
    id: "yarbis",
    label: "Terracota",
    light: { bg: "#f8f7f4", sidebar: "#efede7", panel: "#ffffff", hover: "#e6e3da", border: "#ddd9ce", code: "#f1efe9", user: "#e9e5da", fg: "#1f1e1b", muted: "#6f6b62", accent: "#c96442" },
    dark: { bg: "#1f1e1b", sidebar: "#191816", panel: "#2a2926", hover: "#34322e", border: "#3b3934", code: "#24231f", user: "#393730", fg: "#ece9e1", muted: "#a29e93", accent: "#d97757" },
  },
  {
    id: "medianoche",
    label: "Medianoche",
    light: { bg: "#f5f6fb", sidebar: "#eaecf6", panel: "#ffffff", hover: "#dfe2f1", border: "#d3d7ea", code: "#eef0f8", user: "#e2e5f5", fg: "#161a2e", muted: "#5d6385", accent: "#4f5bd5" },
    dark: { bg: "#0f1222", sidebar: "#0b0d1a", panel: "#171b31", hover: "#21263f", border: "#2a3050", code: "#13172a", user: "#262c4a", fg: "#e6e8f5", muted: "#9aa0c3", accent: "#7c87ff" },
  },
  {
    id: "bosque",
    label: "Bosque",
    light: { bg: "#f4f7f2", sidebar: "#e8eee4", panel: "#ffffff", hover: "#dce6d6", border: "#cfdbc8", code: "#edf2ea", user: "#dfe9d9", fg: "#18221a", muted: "#5d6b5f", accent: "#2f7d4f" },
    dark: { bg: "#131a15", sidebar: "#0f1511", panel: "#1b241d", hover: "#253027", border: "#2e3b31", code: "#171f19", user: "#283629", fg: "#e3ebe4", muted: "#98a99b", accent: "#4caf74" },
  },
  {
    id: "lavanda",
    label: "Lavanda",
    light: { bg: "#f8f6fc", sidebar: "#efeaf8", panel: "#ffffff", hover: "#e5ddf4", border: "#dacfee", code: "#f1edf9", user: "#e8e0f6", fg: "#1f1830", muted: "#6b6182", accent: "#7c4dcc" },
    dark: { bg: "#17131f", sidebar: "#120f19", panel: "#201a2b", hover: "#2b2339", border: "#352b47", code: "#1b1624", user: "#30273f", fg: "#ece6f6", muted: "#a89dbd", accent: "#a47cf0" },
  },
  {
    id: "alto-contraste",
    label: "Alto contraste",
    light: { bg: "#ffffff", sidebar: "#f2f2f2", panel: "#ffffff", hover: "#e0e0e0", border: "#000000", code: "#f2f2f2", user: "#e6e6e6", fg: "#000000", muted: "#333333", accent: "#0040c0" },
    dark: { bg: "#000000", sidebar: "#0a0a0a", panel: "#000000", hover: "#262626", border: "#ffffff", code: "#141414", user: "#1f1f1f", fg: "#ffffff", muted: "#d4d4d4", accent: "#ffd400" },
  },
  {
    // Negro puro: en pantallas OLED gasta menos bateria y se ve muy limpio de noche.
    id: "oled",
    label: "OLED",
    light: { bg: "#fafafa", sidebar: "#f0f0f0", panel: "#ffffff", hover: "#e6e6e6", border: "#dcdcdc", code: "#f2f2f2", user: "#ececec", fg: "#111111", muted: "#5f5f5f", accent: "#0a84ff" },
    dark: { bg: "#000000", sidebar: "#000000", panel: "#0b0b0b", hover: "#161616", border: "#1f1f1f", code: "#0a0a0a", user: "#151515", fg: "#f2f2f2", muted: "#8e8e93", accent: "#0a84ff" },
  },
  {
    id: "sepia",
    label: "Sepia",
    light: { bg: "#f6efe2", sidebar: "#ede3d0", panel: "#fbf6ec", hover: "#e4d7bf", border: "#d8c8aa", code: "#efe5d2", user: "#e9dcc3", fg: "#3b2f20", muted: "#7a6a52", accent: "#a0522d" },
    dark: { bg: "#221c14", sidebar: "#1b160f", panel: "#2b241a", hover: "#372e22", border: "#433829", code: "#262017", user: "#3a3024", fg: "#eadfca", muted: "#b2a389", accent: "#d08a5a" },
  },
  {
    id: "nord",
    label: "Nórdico",
    light: { bg: "#eceff4", sidebar: "#e5e9f0", panel: "#f8f9fb", hover: "#d8dee9", border: "#cbd2de", code: "#e5e9f0", user: "#dde3ec", fg: "#2e3440", muted: "#5b6577", accent: "#5e81ac" },
    dark: { bg: "#2e3440", sidebar: "#272c36", panel: "#3b4252", hover: "#434c5e", border: "#4c566a", code: "#2b303b", user: "#434c5e", fg: "#eceff4", muted: "#b2bccc", accent: "#88c0d0" },
  },
  {
    id: "rosa",
    label: "Rosa",
    light: { bg: "#fdf4f7", sidebar: "#f8e8ee", panel: "#ffffff", hover: "#f2d9e3", border: "#eccbd8", code: "#faedf2", user: "#f5dde7", fg: "#2d1621", muted: "#7f5a69", accent: "#d6336c" },
    dark: { bg: "#1d1217", sidebar: "#170e12", panel: "#26171e", hover: "#33202a", border: "#3e2733", code: "#211419", user: "#3a2330", fg: "#f6e5ec", muted: "#c19dac", accent: "#f06595" },
  },
  {
    // HUD holografico: cian sobre azul noche, paneles de cristal, rejilla y particulas
    // (efectos en index.css con [data-fx="holo"] y HoloBackdrop.tsx).
    id: "holo",
    label: "Holograma",
    light: { bg: "#e8f7fb", sidebar: "#d9f1f8", panel: "#f5fdff", hover: "#c6e9f3", border: "#9cd5e5", code: "#ddf3f9", user: "#cbecf6", fg: "#03212c", muted: "#3b6d7e", accent: "#00809b" },
    dark: { bg: "#020a12", sidebar: "#03101b", panel: "#061826", hover: "#0b2638", border: "#134560", code: "#04111c", user: "#0a2b40", fg: "#d6f7ff", muted: "#72b9cd", accent: "#3ee6ff" },
  },
];

export type HoloHue = "cian" | "ambar" | "verde" | "rojo";

/** Paletas del Holograma por tono (cian es la del preset). */
export const HOLO_PALETTES: Record<Exclude<HoloHue, "cian">, { light: Palette; dark: Palette }> = {
  ambar: {
    light: { bg: "#fbf4e8", sidebar: "#f6ead6", panel: "#fffbf3", hover: "#f0dcbc", border: "#e3c48f", code: "#f8ecd8", user: "#f3e0c0", fg: "#2a1a03", muted: "#7a5320", accent: "#9a5600" },
    dark: { bg: "#0d0802", sidebar: "#120b03", panel: "#1c1206", hover: "#2b1c0a", border: "#5a3a12", code: "#140c04", user: "#3a260c", fg: "#fff1dc", muted: "#d1a970", accent: "#ffb340" },
  },
  verde: {
    light: { bg: "#e9f8ef", sidebar: "#daf2e4", panel: "#f6fff9", hover: "#c4ead4", border: "#98d6b2", code: "#def5e7", user: "#ccefda", fg: "#032a14", muted: "#33684b", accent: "#00753f" },
    dark: { bg: "#020d07", sidebar: "#03120a", panel: "#061c10", hover: "#0b2b1a", border: "#135c36", code: "#04140b", user: "#0a3a22", fg: "#dcffe9", muted: "#7cc79c", accent: "#3dff8f" },
  },
  rojo: {
    light: { bg: "#fbecee", sidebar: "#f6dde1", panel: "#fff7f8", hover: "#f0c8ce", border: "#e3a1ab", code: "#f9e3e6", user: "#f4d2d7", fg: "#2e0509", muted: "#7f3943", accent: "#b8122a" },
    dark: { bg: "#120304", sidebar: "#170406", panel: "#22070a", hover: "#350c11", border: "#6b1a22", code: "#190508", user: "#45121a", fg: "#ffe0e3", muted: "#e0939b", accent: "#ff5a69" },
  },
};

/** Paleta del preset, con el tono elegido si es el Holograma. */
export function presetPalettes(value: Pick<Appearance, "preset" | "holo_hue">): { light: Palette; dark: Palette } {
  const preset = PRESETS.find((p) => p.id === value.preset) ?? PRESETS[0]!;
  if (preset.id === "holo" && value.holo_hue && value.holo_hue !== "cian") return HOLO_PALETTES[value.holo_hue] ?? preset;
  return preset;
}

/** El tema Holograma activa los efectos HUD (fondo animado, orbe con anillos, arranque). */
export function isHolo(value: Pick<Appearance, "preset">): boolean {
  return value.preset === "holo";
}

export const ACCENT_SWATCHES = ["#22a3c4", "#c96442", "#e0533d", "#d97706", "#2f7d4f", "#0e7490", "#2563eb", "#4f5bd5", "#7c4dcc", "#db2777"];

const FONTS: Record<Appearance["font"], string> = {
  system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif',
  serif: 'Charter, "Bitstream Charter", "Sitka Text", Cambria, Georgia, serif',
  mono: '"Cascadia Code", "JetBrains Mono", "SF Mono", Consolas, monospace',
  rounded: 'ui-rounded, "SF Pro Rounded", "Nunito", "Segoe UI Variable", system-ui, sans-serif',
};
const WIDTHS: Record<Appearance["chat_width"], string> = { narrow: "40rem", normal: "48rem", wide: "64rem" };
const SIDEBAR_WIDTHS: Record<Appearance["sidebar_width"], string> = { narrow: "14rem", normal: "16rem", wide: "20rem" };
const AVATAR_RADII: Record<Appearance["avatar_shape"], string> = { circle: "9999px", rounded: "28%", square: "0px" };
/** Radios de Tailwind (rounded-sm…2xl) segun las esquinas elegidas, en rem. */
const RADII: Record<Appearance["corners"], [number, number, number, number, number]> = {
  square: [0, 0.125, 0.1875, 0.25, 0.3125],
  normal: [0.25, 0.375, 0.5, 0.75, 1],
  round: [0.375, 0.625, 0.875, 1.125, 1.5],
};
const STORAGE_KEY = "yarbis.appearance";

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** Luminancia relativa WCAG de un #rrggbb. */
export function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16);
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/**
 * Texto sobre el acento (botones): blanco mientras se lea bien (contraste WCAG >= 3,
 * el de componentes y texto en negrita); con acentos claros (amarillo, lima) casi negro.
 */
export function onAccent(accent: string): string {
  return contrast(accent, "#ffffff") >= 3 ? "#ffffff" : "#111111";
}

function minutes(hhmm: string, fallback: number): number {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm);
  return m ? Number(m[1]) * 60 + Number(m[2]) : fallback;
}

/** Tema "schedule": oscuro entre `dark_from` y `light_from` (cruza la medianoche si hace falta). */
export function scheduledDark(lightFrom: string, darkFrom: string, now: Date): boolean {
  const light = minutes(lightFrom, 7 * 60);
  const dark = minutes(darkFrom, 20 * 60);
  const t = now.getHours() * 60 + now.getMinutes();
  if (light === dark) return false;
  return light < dark ? t < light || t >= dark : t >= dark && t < light;
}

export function isDark(theme: Theme, prefersDark: boolean, value?: Pick<Appearance, "theme_light_from" | "theme_dark_from">, now = new Date()): boolean {
  if (theme === "schedule") return scheduledDark(value?.theme_light_from ?? "07:00", value?.theme_dark_from ?? "20:00", now);
  return theme === "dark" || (theme === "system" && prefersDark);
}

export function normalize(value: Partial<Appearance> | null | undefined): Appearance {
  const merged = { ...DEFAULT_APPEARANCE, ...(value ?? {}) } as Appearance & { ui_sounds?: boolean };
  // Copia guardada por 2.9 (ui_sounds si/no): pasa al modo nuevo.
  if (merged.ui_sounds !== undefined) {
    if (!value || !("ui_feedback" in value)) merged.ui_feedback = merged.ui_sounds ? "sound" : "off";
    delete merged.ui_sounds;
  }
  return merged;
}

/**
 * Contraste mas bajo del acento contra el fondo del tema (claro y oscuro). Por debajo de
 * 3 (WCAG para componentes) los enlaces, iconos y bordes de foco se leen mal.
 */
export function accentContrast(value: Appearance): number {
  const preset = presetPalettes(value);
  const accent = resolvedAccent(value);
  const backgrounds = value.theme === "light" ? [preset.light.bg] : value.theme === "dark" ? [preset.dark.bg] : [preset.light.bg, preset.dark.bg];
  return Math.min(...backgrounds.map((bg) => contrast(accent, bg)));
}

/** Acento efectivo (el propio o el del tema, en claro). */
export function resolvedAccent(value: Appearance): string {
  return value.accent && value.preset !== "alto-contraste" ? value.accent : presetPalettes(value).light.accent;
}

/** Variables CSS que resultan de una apariencia (puro: se puede probar sin navegador). */
export function cssVariables(value: Appearance, dark: boolean): Record<string, string> {
  const palettes = presetPalettes(value);
  const palette = { ...(dark ? palettes.dark : palettes.light) };
  if (value.accent && value.preset !== "alto-contraste") palette.accent = value.accent;
  const vars: Record<string, string> = {};
  for (const [key, color] of Object.entries(palette)) vars[`--color-${key}`] = color;
  vars["--color-on-accent"] = onAccent(palette.accent);
  vars["--font-sans"] = FONTS[value.font] ?? FONTS.system;
  vars["--spacing"] = value.density === "compact" ? "0.2rem" : "0.25rem";
  vars["--chat-max-width"] = WIDTHS[value.chat_width] ?? WIDTHS.normal;
  const radii = RADII[value.corners] ?? RADII.normal;
  (["sm", "md", "lg", "xl", "2xl"] as const).forEach((size, i) => (vars[`--radius-${size}`] = `${radii[i]}rem`));
  vars["--sidebar-width"] = SIDEBAR_WIDTHS[value.sidebar_width] ?? SIDEBAR_WIDTHS.normal;
  vars["--avatar-radius"] = AVATAR_RADII[value.avatar_shape] ?? AVATAR_RADII.circle;
  vars["--chat-bg-blur"] = `${value.chat_background_blur}px`;
  vars["--chat-bg-dim"] = `${value.chat_background_dim}%`;
  return vars;
}

let media: MediaQueryList | null = null;
let clock: ReturnType<typeof setInterval> | null = null;
let current: Appearance = DEFAULT_APPEARANCE;
const listeners = new Set<(a: Appearance) => void>();

function paint() {
  const root = document.documentElement;
  const dark = isDark(current.theme, media?.matches ?? false, current);
  root.dataset.theme = dark ? "dark" : "light";
  root.style.colorScheme = dark ? "dark" : "light";
  for (const [name, value] of Object.entries(cssVariables(current, dark))) root.style.setProperty(name, value);
  root.style.fontSize = `${Math.round(16 * current.font_scale * 100) / 100}px`;
  root.dataset.messages = current.message_style;
  const image = current.chat_background === "image" && current.chat_background_image.startsWith("data:image/");
  root.dataset.chatBg = image ? "image" : current.chat_background === "image" ? "plain" : current.chat_background;
  root.style.setProperty("--chat-bg-image", image ? `url("${current.chat_background_image}")` : "none");
  root.dataset.animations = current.animations;
  if (isHolo(current)) {
    root.dataset.fx = "holo";
    root.dataset.holoIntensity = current.holo_intensity;
  } else {
    delete root.dataset.fx;
    delete root.dataset.holoIntensity;
  }
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", cssVariables(current, dark)["--color-accent"] ?? "#22a3c4");
}

/** Aplica (y recuerda) una apariencia. Con tema "sistema" sigue los cambios del SO. */
export function applyAppearance(value: Partial<Appearance> | null | undefined, { persist = true } = {}) {
  current = normalize(value);
  if (typeof window === "undefined") return;
  if (!media && window.matchMedia) {
    media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener?.("change", paint);
  }
  paint();
  // Tema por horario: repintar cada minuto para cambiar solo a la hora indicada.
  if (current.theme === "schedule" && !clock) clock = setInterval(paint, 60_000);
  if (current.theme !== "schedule" && clock) {
    clearInterval(clock);
    clock = null;
  }
  if (persist) localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
  for (const listener of listeners) listener(current);
}

export function cachedAppearance(): Appearance {
  try {
    return normalize(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null") as Partial<Appearance> | null);
  } catch {
    return DEFAULT_APPEARANCE;
  }
}

export function currentAppearance(): Appearance {
  return current;
}

export function onAppearance(listener: (a: Appearance) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
