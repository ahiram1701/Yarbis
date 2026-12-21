import { LayoutGrid, Link2, Pin } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import type { ApiClient } from "../api/client";
import type { ArtifactInfo } from "../api/types";
import { countUnseen, markSeen, seenIn } from "../lib/artifacts-seen";
import { kindInfo } from "./ArtifactGallery";

const WIDTH = 320;
const MARGIN = 8;

/**
 * Posicion fija bajo el boton y dentro de la ventana. La lista va en un portal: la cabecera
 * del chat recorta lo que se sale (y con el panel de artefactos abierto la columna es estrecha).
 */
export function popoverStyle(anchor: DOMRect, viewport: number): CSSProperties {
  const top = anchor.bottom + 6;
  if (viewport < 768) return { top, left: MARGIN, right: MARGIN };
  const left = Math.min(Math.max(anchor.left, MARGIN), viewport - WIDTH - MARGIN);
  return { top, left, width: WIDTH };
}

/**
 * Los artefactos de esta conversacion, desde la cabecera del chat. Se recarga cuando
 * Yarbis crea o edita uno (`latest` cambia con cada evento artifact.updated).
 *
 * El globito avisa solo de lo nuevo: artefactos o versiones que no has visto (ni en la
 * lista ni abiertos en el panel). Abrir la lista lo quita.
 */
export function ConversationArtifacts({
  api,
  conversationId,
  latest,
  openId,
  onOpen,
  onOpenGallery,
}: {
  api: Pick<ApiClient, "listArtifacts">;
  conversationId: string;
  /** Ultimo artefacto creado o editado en esta conversacion (del estado del chat). */
  latest?: { id: string; version: number } | null;
  /** El que esta abierto en el panel lateral, para marcarlo. */
  openId?: string | null;
  onOpen: (id: string) => void;
  /** Ir a la galeria de todas las conversaciones (opcional). */
  onOpenGallery?: () => void;
}) {
  const [items, setItems] = useState<ArtifactInfo[]>([]);
  const [seen, setSeen] = useState<Record<string, number> | null>(null);
  const [open, setOpen] = useState(false);
  const openRef = useRef(open);
  openRef.current = open;
  const box = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<CSSProperties>({});

  const load = useCallback(() => {
    // Sin aviso si falla: el boton simplemente no aparece.
    // Fijados primero; dentro de cada grupo, en el orden en que se crearon (el del chat).
    api
      .listArtifacts(conversationId)
      .then((list) => {
        // La primera vez en este dispositivo lo que ya habia cuenta como visto: avisar
        // solo de lo que llegue despues. Con la lista abierta, todo esta a la vista.
        if (seenIn(conversationId) === null || openRef.current) markSeen(conversationId, list);
        setSeen(seenIn(conversationId));
        setItems([...list].sort((a, b) => Number(b.pinned) - Number(a.pinned)));
      })
      .catch(() => {});
  }, [api, conversationId]);

  useEffect(() => setSeen(seenIn(conversationId)), [conversationId]);

  // El abierto en el panel lateral ya lo estas viendo (tambien sus versiones nuevas).
  const openItem = items.find((item) => item.id === openId);
  useEffect(() => {
    if (!openItem) return;
    markSeen(conversationId, [openItem]);
    setSeen(seenIn(conversationId));
  }, [conversationId, openItem]);

  useEffect(load, [load, latest?.id, latest?.version]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!box.current?.contains(target) && !panel.current?.contains(target)) setOpen(false);
    };
    const place = () => {
      const anchor = box.current?.getBoundingClientRect();
      if (anchor) setStyle(popoverStyle(anchor, window.innerWidth));
    };
    place();
    window.addEventListener("resize", place);
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
      window.removeEventListener("resize", place);
    };
  }, [open]);

  if (items.length === 0) return null;
  const count = items.length;
  const unseen = countUnseen(items, seen);
  const label = `Artefactos de esta conversación (${count}${unseen ? `, ${unseen} ${unseen === 1 ? "nuevo" : "nuevos"}` : ""})`;

  return (
    <div className="relative shrink-0" ref={box}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        title={unseen ? label : "Artefactos de esta conversación"}
        className="btn-icon relative text-muted pointer-coarse:size-10"
        onClick={() => {
          setOpen(!open);
          if (open) return;
          markSeen(conversationId, items);
          setSeen(seenIn(conversationId));
          load();
        }}
      >
        <LayoutGrid className="size-4" />
        {unseen > 0 && (
          <span
            data-testid="new-artifacts"
            className="absolute -right-0.5 -top-0.5 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-semibold text-on-accent"
          >
            {unseen > 9 ? "9+" : unseen}
          </span>
        )}
      </button>
      {open && createPortal(
        <div
          ref={panel}
          style={style}
          className="toast-in fixed z-50 overflow-hidden rounded-xl border border-border shadow-xl [background:linear-gradient(var(--color-panel),var(--color-panel)),var(--color-bg)]"
          role="dialog"
          aria-label="Artefactos de esta conversación"
        >
          <div className="border-b border-border px-3 py-2 text-sm font-medium">Artefactos de esta conversación</div>
          <ul className="max-h-[min(24rem,60vh)] overflow-y-auto py-1">
            {items.map((item) => {
              const { label, icon: Icon } = kindInfo(item.kind);
              const current = item.id === openId;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    data-testid="conversation-artifact"
                    aria-current={current || undefined}
                    className={`flex w-full items-start gap-2 border-l-2 px-3 py-2 text-left text-sm hover:bg-hover ${current ? "border-accent bg-hover" : "border-transparent"}`}
                    onClick={() => {
                      setOpen(false);
                      onOpen(item.id);
                    }}
                  >
                    <Icon className="mt-0.5 size-4 shrink-0 text-accent" />
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 font-medium">{item.title}</span>
                      <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
                        <span>{label}</span>
                        <span>v{item.version}</span>
                        <span>{new Date(item.updated_at).toLocaleDateString("es", { day: "numeric", month: "short" })}</span>
                        {item.shared && (
                          <span className="flex items-center gap-0.5 text-accent">
                            <Link2 className="size-3" /> compartido
                          </span>
                        )}
                      </span>
                    </span>
                    {item.pinned && <Pin aria-label="Fijado" className="mt-0.5 size-3.5 shrink-0 text-accent" />}
                  </button>
                </li>
              );
            })}
          </ul>
          {onOpenGallery && (
            <button
              type="button"
              className="w-full border-t border-border px-3 py-2 text-left text-xs text-muted hover:bg-hover hover:text-fg"
              onClick={() => {
                setOpen(false);
                onOpenGallery();
              }}
            >
              Ver todos los artefactos
            </button>
          )}
        </div>,
        document.body,
      )}
    </div>
  );
}
