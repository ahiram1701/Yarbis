/**
 * Personalizacion visual: temas completos, acento, tipografia, densidad e identidad.
 *
 * Todo se aplica con variables CSS en <html> (las mismas que usa Tailwind: --color-*,
 * --font-sans, --spacing), asi cada componente cambia sin tocar su codigo. Se guarda
 * una copia en localStorage para pintarla antes de conectar con el motor (sin destello).
 */

export type Theme = "system" | "light" | "dark";
export type PresetId = "oceano" | "yarbis" | "medianoche" | "bosque" | "oceano" | "lavanda" | "alto-contraste";

export interface Appearance {
  defaults_version?: number;
  theme: Theme;
  preset: PresetId;
  accent: string | null;
  font: "system" | "serif" | "mono" | "rounded";
  font_scale: number;
  density: "comfortable" | "compact";
  chat_width: "narrow" | "normal" | "wide";
  corners: "square" | "normal" | "round";
  message_style: "bubbles" | "document";
  chat_background: "plain" | "gradient" | "dots";
  assistant_name: string;
  assistant_avatar: string;
  app_icon: "orb" | "accent" | "dark" | "light" | "avatar" | "custom";
}

export const DEFAULT_APPEARANCE: Appearance = {
  defaults_version: 2,
  theme: "system",
  preset: "oceano",
  accent: null,
  font: "system",
  font_scale: 1,
  density: "comfortable",
  chat_width: "normal",
  corners: "normal",
  message_style: "bubbles",
  chat_background: "plain",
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
];

export const ACCENT_SWATCHES = ["#22a3c4", "#c96442", "#e0533d", "#d97706", "#2f7d4f", "#0e7490", "#2563eb", "#4f5bd5", "#7c4dcc", "#db2777"];

const FONTS: Record<Appearance["font"], string> = {
  system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif',
  serif: 'Charter, "Bitstream Charter", "Sitka Text", Cambria, Georgia, serif',
  mono: '"Cascadia Code", "JetBrains Mono", "SF Mono", Consolas, monospace',
  rounded: 'ui-rounded, "SF Pro Rounded", "Nunito", "Segoe UI Variable", system-ui, sans-serif',
};
const WIDTHS: Record<Appearance["chat_width"], string> = { narrow: "40rem", normal: "48rem", wide: "64rem" };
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

export function isDark(theme: Theme, prefersDark: boolean): boolean {
  return theme === "dark" || (theme === "system" && prefersDark);
}

export function normalize(value: Partial<Appearance> | null | undefined): Appearance {
  return { ...DEFAULT_APPEARANCE, ...(value ?? {}) };
}

/**
 * Contraste mas bajo del acento contra el fondo del tema (claro y oscuro). Por debajo de
 * 3 (WCAG para componentes) los enlaces, iconos y bordes de foco se leen mal.
 */
export function accentContrast(value: Appearance): number {
  const preset = PRESETS.find((p) => p.id === value.preset) ?? PRESETS[0]!;
  const accent = resolvedAccent(value);
  const backgrounds = value.theme === "light" ? [preset.light.bg] : value.theme === "dark" ? [preset.dark.bg] : [preset.light.bg, preset.dark.bg];
  return Math.min(...backgrounds.map((bg) => contrast(accent, bg)));
}

/** Acento efectivo (el propio o el del tema, en claro). */
export function resolvedAccent(value: Appearance): string {
  const preset = PRESETS.find((p) => p.id === value.preset) ?? PRESETS[0]!;
  return value.accent && value.preset !== "alto-contraste" ? value.accent : preset.light.accent;
}

/** Variables CSS que resultan de una apariencia (puro: se puede probar sin navegador). */
export function cssVariables(value: Appearance, dark: boolean): Record<string, string> {
  const preset = PRESETS.find((p) => p.id === value.preset) ?? PRESETS[0]!;
  const palette = { ...(dark ? preset.dark : preset.light) };
  if (value.accent && value.preset !== "alto-contraste") palette.accent = value.accent;
  const vars: Record<string, string> = {};
  for (const [key, color] of Object.entries(palette)) vars[`--color-${key}`] = color;
  vars["--color-on-accent"] = onAccent(palette.accent);
  vars["--font-sans"] = FONTS[value.font] ?? FONTS.system;
  vars["--spacing"] = value.density === "compact" ? "0.2rem" : "0.25rem";
  vars["--chat-max-width"] = WIDTHS[value.chat_width] ?? WIDTHS.normal;
  const radii = RADII[value.corners] ?? RADII.normal;
  (["sm", "md", "lg", "xl", "2xl"] as const).forEach((size, i) => (vars[`--radius-${size}`] = `${radii[i]}rem`));
  return vars;
}

let media: MediaQueryList | null = null;
let current: Appearance = DEFAULT_APPEARANCE;
const listeners = new Set<(a: Appearance) => void>();

function paint() {
  const root = document.documentElement;
  const dark = isDark(current.theme, media?.matches ?? false);
  root.dataset.theme = dark ? "dark" : "light";
  root.style.colorScheme = dark ? "dark" : "light";
  for (const [name, value] of Object.entries(cssVariables(current, dark))) root.style.setProperty(name, value);
  root.style.fontSize = `${Math.round(16 * current.font_scale * 100) / 100}px`;
  root.dataset.messages = current.message_style;
  root.dataset.chatBg = current.chat_background;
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
