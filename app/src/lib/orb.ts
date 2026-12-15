/**
 * El logo de Yarbis («Orbe»): anillo exterior, bobinas segmentadas, halo y nucleo.
 * Proporciones relativas al lado del icono; son las mismas que
 * `src-tauri/icons/source/yarbis-orb.svg` (lado 1024). Diseno propio.
 */

export const ORB = {
  inset: 32 / 1024,
  radius: 230 / 1024,
  ring: { r: 358 / 1024, width: 41 / 1024 },
  coils: { r: 256 / 1024, width: 54 / 1024, segments: 7, gapRatio: 1 / 3 },
  halo: { r: 154 / 1024, opacity: 0.35 },
  core: { r: 95 / 1024 },
} as const;

/** Por debajo de este tamaño (px) se usa la version simple: las bobinas serian ruido. */
export const SMALL_ORB_PX = 40;
const SMALL = { ring: { r: 330 / 1024, width: 100 / 1024 }, core: { r: 150 / 1024 } };

export interface OrbColors {
  background: string | null; // null = sin fondo (solo el orbe)
  ink: string;
}

function coilDash(size: number): [number, number] {
  const circumference = 2 * Math.PI * ORB.coils.r * size;
  const period = circumference / ORB.coils.segments;
  return [period * (1 - ORB.coils.gapRatio), period * ORB.coils.gapRatio];
}

/** SVG del orbe (para la interfaz: barra lateral, chat vacio, vista previa). */
export function orbSvg(size: number, { background, ink }: OrbColors, { full = false } = {}): string {
  const c = size / 2;
  const small = size < SMALL_ORB_PX;
  // `full`: fondo a sangre, sin su propio cuadro redondeado (la forma la recorta quien lo
  // muestra, p. ej. el avatar con --avatar-radius). Sin `full`: como el icono de la app.
  const inset = background && !small && !full ? ORB.inset * size : 0;
  const rx = full ? 0 : ORB.radius * size;
  const bg = background
    ? `<rect x="${inset}" y="${inset}" width="${size - 2 * inset}" height="${size - 2 * inset}" rx="${rx}" fill="${background}"/>`
    : "";
  if (small) {
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">${bg}<circle cx="${c}" cy="${c}" r="${SMALL.ring.r * size}" fill="none" stroke="${ink}" stroke-width="${SMALL.ring.width * size}"/><circle cx="${c}" cy="${c}" r="${SMALL.core.r * size}" fill="${ink}"/></svg>`;
  }
  const [dash, gap] = coilDash(size);
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">${bg}` +
    `<circle cx="${c}" cy="${c}" r="${ORB.ring.r * size}" fill="none" stroke="${ink}" stroke-width="${ORB.ring.width * size}"/>` +
    `<circle cx="${c}" cy="${c}" r="${ORB.coils.r * size}" fill="none" stroke="${ink}" stroke-width="${ORB.coils.width * size}" stroke-dasharray="${dash} ${gap}" transform="rotate(-90 ${c} ${c})"/>` +
    `<circle cx="${c}" cy="${c}" r="${ORB.halo.r * size}" fill="${ink}" fill-opacity="${ORB.halo.opacity}"/>` +
    `<circle cx="${c}" cy="${c}" r="${ORB.core.r * size}" fill="${ink}"/></svg>`
  );
}

export function orbDataUrl(size: number, colors: OrbColors, options: { full?: boolean } = {}): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(orbSvg(size, colors, options))}`;
}

/** Dibuja el orbe en un canvas (para generar el PNG del icono de la app). */
export function drawOrb(ctx: CanvasRenderingContext2D, size: number, { background, ink }: OrbColors, { full = false } = {}) {
  const c = size / 2;
  const small = size < SMALL_ORB_PX;
  if (background) {
    const inset = full || small ? 0 : ORB.inset * size;
    ctx.fillStyle = background;
    ctx.beginPath();
    ctx.roundRect(inset, inset, size - 2 * inset, size - 2 * inset, full ? 0 : ORB.radius * size);
    ctx.fill();
  }
  const ring = (r: number, width: number, dash: number[] = []) => {
    ctx.beginPath();
    ctx.setLineDash(dash);
    ctx.lineWidth = width;
    ctx.strokeStyle = ink;
    ctx.arc(c, c, r, -Math.PI / 2, (3 * Math.PI) / 2);
    ctx.stroke();
    ctx.setLineDash([]);
  };
  const disc = (r: number, alpha = 1) => {
    ctx.globalAlpha = alpha;
    ctx.fillStyle = ink;
    ctx.beginPath();
    ctx.arc(c, c, r, 0, 2 * Math.PI);
    ctx.fill();
    ctx.globalAlpha = 1;
  };
  if (small) {
    ring(SMALL.ring.r * size, SMALL.ring.width * size);
    disc(SMALL.core.r * size);
    return;
  }
  ring(ORB.ring.r * size, ORB.ring.width * size);
  ring(ORB.coils.r * size, ORB.coils.width * size, coilDash(size));
  disc(ORB.halo.r * size, ORB.halo.opacity);
  disc(ORB.core.r * size);
}
