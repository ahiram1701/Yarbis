/**
 * Icono de la app (ventana, barra de tareas, bandeja y PWA). Lo dibuja la interfaz en
 * un canvas de 512 px y el motor lo guarda; «orb» es el del instalador y no se sube.
 */
import { onAccent, resolvedAccent, type Appearance } from "./appearance";
import { drawCover, loadImage } from "./images";
import { drawOrb, orbDataUrl, type OrbColors } from "./orb";

export type AppIconChoice = Appearance["app_icon"];
export const ICON_PX = 512;
export const BASE_ACCENT = "#22a3c4";
const DARK_BG = "#14161c";
const LIGHT_BG = "#f8f7f4";

export const APP_ICON_CHOICES: { value: AppIconChoice; label: string }[] = [
  { value: "orb", label: "Orbe" },
  { value: "accent", label: "Con tu acento" },
  { value: "dark", label: "Oscuro" },
  { value: "light", label: "Claro" },
  { value: "avatar", label: "Avatar" },
  { value: "custom", label: "Imagen propia" },
];

/** Colores del orbe para cada opcion (las de avatar e imagen propia no lo usan). */
export function orbColors(choice: AppIconChoice, look: Appearance): OrbColors {
  const accent = resolvedAccent(look);
  switch (choice) {
    case "accent":
      return { background: accent, ink: onAccent(accent) };
    case "dark":
      return { background: DARK_BG, ink: accent };
    case "light":
      return { background: LIGHT_BG, ink: accent };
    default:
      return { background: BASE_ACCENT, ink: "#ffffff" };
  }
}

/**
 * Lo que determina el icono: si cambia al guardar, hay que volver a subirlo.
 * (La imagen propia se sube cuando se elige; no depende de nada mas.)
 */
export function iconKey(look: Appearance): string {
  const { app_icon: choice } = look;
  if (choice === "orb" || choice === "custom") return choice;
  if (choice === "avatar") return JSON.stringify([choice, resolvedAccent(look), look.assistant_avatar]);
  return JSON.stringify([choice, resolvedAccent(look)]);
}

function squircle(ctx: CanvasRenderingContext2D, size: number) {
  const inset = (32 / 1024) * size;
  ctx.beginPath();
  ctx.roundRect(inset, inset, size - 2 * inset, size - 2 * inset, (230 / 1024) * size);
}

async function drawAvatar(ctx: CanvasRenderingContext2D, size: number, look: Appearance) {
  const accent = resolvedAccent(look);
  squircle(ctx, size);
  ctx.fillStyle = accent;
  ctx.fill();
  const avatar = look.assistant_avatar;
  if (avatar.startsWith("data:image/")) {
    const image = await loadImage(avatar);
    const inner = size * 0.72;
    const at = (size - inner) / 2;
    ctx.save();
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, inner / 2, 0, 2 * Math.PI);
    ctx.clip();
    drawCover(ctx, image, at, at, inner);
    ctx.restore();
  } else if (avatar && !avatar.startsWith("live:")) {
    ctx.font = `${Math.round(size * 0.56)}px "Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(avatar, size / 2, size * 0.54);
  } else {
    // Logo o avatar vivo (el icono no se anima): el orbe.
    drawOrb(ctx, size, { background: null, ink: onAccent(accent) });
  }
}

async function drawCustom(ctx: CanvasRenderingContext2D, size: number, src: string) {
  const image = await loadImage(src);
  ctx.save();
  squircle(ctx, size);
  ctx.clip();
  drawCover(ctx, image, 0, 0, size);
  ctx.restore();
}

/** PNG del icono elegido. `custom` es la imagen subida (data URL). */
export async function renderAppIcon(look: Appearance, custom?: string | null): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = ICON_PX;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Sin canvas");
  if (look.app_icon === "avatar") await drawAvatar(ctx, ICON_PX, look);
  else if (look.app_icon === "custom") {
    if (!custom) throw new Error("Falta la imagen del icono");
    await drawCustom(ctx, ICON_PX, custom);
  } else drawOrb(ctx, ICON_PX, orbColors(look.app_icon, look));
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("No pude generar el icono"))), "image/png"),
  );
}

/** Vista previa barata (SVG) para las opciones del orbe; las demas usan el PNG. */
export function orbPreview(choice: AppIconChoice, look: Appearance, size: number): string {
  return orbDataUrl(size, orbColors(choice, look));
}

/** Pone el favicon de la pestaña (web y PWA). */
export function setFavicon(href: string) {
  let link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  link.type = "image/png";
  link.href = href;
}

let applied: number | null | undefined;
let latestCall = 0;

/**
 * Aplica el icono guardado en el motor: favicon (web y PWA) y, en el escritorio,
 * ventana y bandeja. Al guardar llegan varios avisos seguidos: gana la ultima
 * llamada (una respuesta vieja que llega tarde no deja el icono anterior).
 */
export async function syncAppIcon(api: {
  appIconStatus: () => Promise<{ version?: number | null }>;
  appIconUrl: (size: 192 | 512, version: number) => string;
}): Promise<void> {
  const call = ++latestCall;
  const stale = () => call !== latestCall;
  const version = (await api.appIconStatus()).version ?? null;
  if (stale() || version === applied) return;
  const { isDesktop, setAppIcon } = await import("./desktop");
  let png: Uint8Array | null = null;
  if (version !== null && isDesktop()) {
    const response = await fetch(api.appIconUrl(512, version));
    if (!response.ok) throw new Error(`Icono no disponible (${response.status})`);
    png = new Uint8Array(await response.arrayBuffer());
  }
  if (stale()) return;
  setFavicon(version === null ? "/icons/favicon-32.png" : api.appIconUrl(192, version));
  if (isDesktop()) await setAppIcon(png);
  applied = version; // solo tras aplicarlo: si falla, el siguiente aviso lo reintenta
}

/** Solo para pruebas. */
export function resetAppIconSync() {
  applied = undefined;
  latestCall = 0;
}
