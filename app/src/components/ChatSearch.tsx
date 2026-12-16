import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ChatItem } from "../lib/chat-state";
import { canHighlight, findRanges, fold } from "../lib/text-search";

export { fold };

/** Indices de los mensajes que contienen `query`. */
export function findMatches(items: ChatItem[], query: string): number[] {
  const q = fold(query.trim());
  if (q.length < 2) return [];
  const out: number[] = [];
  items.forEach((item, i) => {
    if (item.kind !== "notice" && fold(item.text).includes(q)) out.push(i);
  });
  return out;
}

export type SearchWho = "all" | "user" | "assistant";
const WHO: Array<{ value: SearchWho; label: string }> = [
  { value: "all", label: "Todo" },
  { value: "user", label: "Tú" },
  { value: "assistant", label: "Yarbis" },
];

/**
 * Buscar dentro de la conversacion (Ctrl/⌘+F o la lupa). Resalta cada aparicion de la palabra
 * en el texto, marca la actual y la centra en pantalla; empieza por la mas reciente.
 * Intro va a la anterior (mas arriba), Mayus+Intro a la siguiente, Esc cierra.
 */
export function ChatSearch({
  items,
  initial = "",
  root,
  onJump,
  onClose,
}: {
  items: ChatItem[];
  initial?: string;
  /** Lista de mensajes donde buscar. */
  root: () => HTMLElement | null;
  /** Sin resaltado del navegador: salta al mensaje y lo destaca. */
  onJump: (key: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState(initial);
  const [who, setWho] = useState<SearchWho>("all");
  const [ranges, setRanges] = useState<Range[]>([]);
  // Posicion contada desde el final (0 = la aparicion mas reciente), asi no se mueve
  // cuando llega texto nuevo al final mientras Yarbis responde.
  const [back, setBack] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const active = query.trim().length >= 2;

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);
  useEffect(() => setBack(0), [query, who]);

  // Volver a buscar cuando cambia el texto buscado, el filtro o los mensajes.
  useLayoutEffect(() => {
    const list = root();
    if (!list || !active) return setRanges([]);
    const selector = who === "all" ? "[data-search-text]" : `[data-kind="${who}"] [data-search-text]`;
    setRanges([...list.querySelectorAll(selector)].flatMap((el) => findRanges(el, query)));
  }, [items, query, who, active, root]);

  const index = ranges.length ? ranges.length - 1 - Math.min(back, ranges.length - 1) : -1;
  const current = ranges[index];

  // Pintar: todas las apariciones y, encima, la actual.
  useEffect(() => {
    if (!canHighlight()) return;
    CSS.highlights.set("chat-search", new Highlight(...ranges));
    CSS.highlights.set("chat-search-current", current ? new Highlight(current) : new Highlight());
    return () => {
      CSS.highlights.delete("chat-search");
      CSS.highlights.delete("chat-search-current");
    };
  }, [ranges, current]);

  // Llevar la actual al centro de la vista (solo al cambiar de aparicion o de busqueda).
  const shown = useRef<string>("");
  useEffect(() => {
    if (!current) return;
    const id = `${query}|${who}|${back}`;
    if (shown.current === id) return;
    shown.current = id;
    const host = current.startContainer.parentElement;
    const item = host?.closest<HTMLElement>("[data-item]");
    if (canHighlight()) host?.scrollIntoView({ block: "center", behavior: "smooth" });
    else if (item?.dataset.item) onJump(item.dataset.item);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, query, who, back]);

  const step = (delta: number) => ranges.length && setBack((b) => (Math.min(b, ranges.length - 1) + delta + ranges.length) % ranges.length);

  return (
    <div className="border-b border-border bg-panel px-3 py-1.5 md:px-5" role="search" data-testid="chat-search">
      <div className="flex items-center gap-1">
        <input
          ref={input}
          type="search"
          aria-label="Buscar en esta conversación"
          placeholder="Buscar en esta conversación…"
          className="min-w-0 flex-1 bg-transparent py-1 text-sm outline-none placeholder:text-muted"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            if (e.key === "Enter" || e.key === "F3") {
              e.preventDefault();
              step(e.shiftKey ? -1 : 1);
            }
          }}
        />
        <span className="shrink-0 text-xs tabular-nums text-muted" aria-live="polite" data-testid="chat-search-count">
          {!active ? "" : ranges.length ? `${index + 1} de ${ranges.length}` : "Sin resultados"}
        </span>
        <button type="button" aria-label="Resultado anterior" title="Anterior (Intro)" className="btn-icon pointer-coarse:size-10" disabled={!ranges.length} onClick={() => step(1)}>
          <ChevronUp className="size-4" />
        </button>
        <button type="button" aria-label="Resultado siguiente" title="Siguiente (Mayús+Intro)" className="btn-icon pointer-coarse:size-10" disabled={!ranges.length} onClick={() => step(-1)}>
          <ChevronDown className="size-4" />
        </button>
        <button type="button" aria-label="Cerrar búsqueda" title="Cerrar (Esc)" className="btn-icon pointer-coarse:size-10" onClick={onClose}>
          <X className="size-4" />
        </button>
      </div>
      <div className="flex items-center gap-1 pb-0.5" role="radiogroup" aria-label="Buscar en los mensajes de">
        {WHO.map((w) => (
          <button
            key={w.value}
            type="button"
            role="radio"
            aria-checked={who === w.value}
            className={`rounded-full border px-2.5 py-0.5 text-xs pointer-coarse:py-1 ${who === w.value ? "border-accent bg-accent/15 text-fg" : "border-border text-muted hover:text-fg"}`}
            onClick={() => setWho(w.value)}
          >
            {w.label}
          </button>
        ))}
      </div>
    </div>
  );
}
