import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ChatItem } from "../lib/chat-state";

/** Minusculas y sin tildes, para buscar sin importar acentos. */
export function fold(text: string): string {
  return text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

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

/**
 * Buscar dentro de la conversacion (Ctrl/⌘+F o la lupa): salta entre los mensajes que
 * coinciden, del mas reciente al mas antiguo, y los resalta un momento.
 */
export function ChatSearch({
  items,
  initial = "",
  onJump,
  onClose,
}: {
  items: ChatItem[];
  initial?: string;
  onJump: (key: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState(initial);
  const [pos, setPos] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const matches = useMemo(() => findMatches(items, query), [items, query]);
  const current = matches.length ? matches[matches.length - 1 - (pos % matches.length)] : undefined;

  useEffect(() => input.current?.focus(), []);
  useEffect(() => setPos(0), [query]);
  useEffect(() => {
    if (current !== undefined) onJump(items[current]!.key);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, query]);

  const step = (delta: number) => matches.length && setPos((p) => (p + delta + matches.length) % matches.length);

  return (
    <div className="flex items-center gap-1 border-b border-border bg-panel px-3 py-1.5 md:px-5" role="search" data-testid="chat-search">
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
          if (e.key === "Enter") step(e.shiftKey ? -1 : 1);
        }}
      />
      <span className="shrink-0 text-xs text-muted" aria-live="polite">
        {query.trim().length < 2 ? "" : matches.length ? `${(pos % matches.length) + 1} de ${matches.length}` : "Sin resultados"}
      </span>
      <button type="button" aria-label="Resultado anterior" className="btn-icon pointer-coarse:size-10" disabled={!matches.length} onClick={() => step(1)}>
        <ChevronUp className="size-4" />
      </button>
      <button type="button" aria-label="Resultado siguiente" className="btn-icon pointer-coarse:size-10" disabled={!matches.length} onClick={() => step(-1)}>
        <ChevronDown className="size-4" />
      </button>
      <button type="button" aria-label="Cerrar búsqueda" className="btn-icon pointer-coarse:size-10" onClick={onClose}>
        <X className="size-4" />
      </button>
    </div>
  );
}
