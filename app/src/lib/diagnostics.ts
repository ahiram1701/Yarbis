/**
 * Diagnostico de dibujo para el movil. En algunos iPhone el titulo de las conversaciones
 * ocupa su sitio pero no se pinta, y no se reproduce en el simulador. Al abrir el cajon
 * (una vez por carga, solo en pantallas tactiles), se miden la fila y sus textos y se
 * envian al motor del propio equipo (`client-diagnostics.jsonl` en la carpeta de Yarbis).
 * No incluye el texto de los mensajes: solo el titulo de la primera fila y medidas.
 */
import type { ApiClient } from "../api/client";

const STYLE_KEYS = [
  "display",
  "position",
  "zIndex",
  "color",
  "webkitTextFillColor",
  "opacity",
  "visibility",
  "backgroundColor",
  "fontFamily",
  "fontSize",
  "fontWeight",
  "lineHeight",
  "letterSpacing",
  "textIndent",
  "overflow",
  "textOverflow",
  "whiteSpace",
  "webkitLineClamp",
  "webkitBoxOrient",
  "transform",
  "filter",
  "mixBlendMode",
  "textShadow",
  "clipPath",
  "webkitUserSelect",
  "contentVisibility",
  "flex",
  "minWidth",
  "width",
  "height",
] as const;

let sent = false;

function describe(el: Element | null) {
  if (!el) return null;
  const style = getComputedStyle(el) as unknown as Record<string, string>;
  const rect = el.getBoundingClientRect();
  const styles: Record<string, string> = {};
  for (const key of STYLE_KEYS) styles[key] = String(style[key] ?? "");
  const range = document.createRange();
  range.selectNodeContents(el);
  const textRects = Array.from(range.getClientRects()).map((r) => [r.x, r.y, r.width, r.height].map((n) => Math.round(n * 10) / 10));
  return {
    tag: el.tagName.toLowerCase(),
    className: typeof el.className === "string" ? el.className.slice(0, 300) : "",
    rect: [rect.x, rect.y, rect.width, rect.height].map((n) => Math.round(n * 10) / 10),
    textLength: el.textContent?.length ?? 0,
    innerTextLength: (el as HTMLElement).innerText?.length ?? 0,
    textRects,
    styles,
  };
}

function ancestors(el: Element | null, stop: Element | null) {
  const out: Array<{ tag: string; className: string; opacity: string; color: string; visibility: string; filter: string; transform: string }> = [];
  for (let node = el?.parentElement ?? null; node && node !== stop?.parentElement; node = node.parentElement) {
    const s = getComputedStyle(node);
    out.push({
      tag: node.tagName.toLowerCase(),
      className: typeof node.className === "string" ? node.className.slice(0, 200) : "",
      opacity: s.opacity,
      color: s.color,
      visibility: s.visibility,
      filter: s.filter,
      transform: s.transform,
    });
  }
  return out;
}

/** Mide la primera fila de la barra lateral y la envia al motor (una vez por carga). */
export function reportSidebarRow(api: ApiClient) {
  if (sent || !window.matchMedia?.("(pointer: coarse)").matches) return;
  const row = document.querySelector('[data-testid="conversation-row"]');
  const title = row?.querySelector('[data-testid="conversation-title"]') ?? null;
  if (!row || !title) return;
  sent = true;
  const preview = row.querySelector('[data-testid="conversation-preview"]');
  const aside = row.closest("aside");
  const rect = title.getBoundingClientRect();
  const hit = document.elementFromPoint(rect.x + Math.min(rect.width / 2, 20), rect.y + rect.height / 2);
  const family = getComputedStyle(title).fontFamily;
  const root = document.documentElement;
  const data = {
    version: __APP_VERSION__,
    userAgent: navigator.userAgent,
    standalone: Boolean((navigator as unknown as { standalone?: boolean }).standalone) || window.matchMedia("(display-mode: standalone)").matches,
    viewport: [window.innerWidth, window.innerHeight, window.devicePixelRatio],
    root: { ...root.dataset, style: root.getAttribute("style")?.slice(0, 1500) ?? "" },
    titleText: title.textContent?.slice(0, 80) ?? "",
    fontAvailable: document.fonts?.check?.(`14px ${family}`) ?? null,
    hit: hit ? { tag: hit.tagName.toLowerCase(), className: typeof hit.className === "string" ? hit.className.slice(0, 200) : "", isTitle: hit === title || title.contains(hit) } : null,
    title: describe(title),
    preview: describe(preview),
    rowButton: describe(title.closest('[role="button"]')),
    row: describe(row),
    aside: describe(aside),
    chain: ancestors(title, aside),
  };
  void api.clientDiagnostic("sidebar-row", data).catch(() => {});
}
