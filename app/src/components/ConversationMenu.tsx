import { Archive, ArchiveRestore, FileDown, Folder, FolderMinus, MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ConversationInfo, ProjectInfo } from "../api/types";
import { ProjectMark } from "./ProjectMark";

/** Menu «⋯» de una conversacion: fijar, renombrar, mover a un proyecto, archivar y borrar. */
export function ConversationMenu({
  conversation,
  projects,
  onRename,
  onMove,
  onArchive,
  onDelete,
  onPin,
  openSignal = 0,
  className = "",
  onExport,
  confirmDelete = false,
  visible = false,
}: {
  /** Copiar la conversacion como Markdown (solo en la cabecera del chat). */
  onExport?: () => void;
  /** Pedir confirmacion dentro del propio menu antes de borrar. */
  confirmDelete?: boolean;
  /** Boton siempre visible (en la cabecera; en la fila aparece al pasar el raton). */
  visible?: boolean;
  conversation: ConversationInfo;
  projects: ProjectInfo[];
  onRename: () => void;
  onMove: (projectId: string | null) => void;
  onArchive: (archived: boolean) => void;
  onDelete: () => void;
  onPin?: (pinned: boolean) => void;
  /** Al cambiar, abre el menu (pulsacion larga sobre la fila en el movil). */
  openSignal?: number;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [moving, setMoving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [up, setUp] = useState(false); // cerca del borde inferior: se abre hacia arriba
  const box = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const current = (conversation.settings as { project_id?: string | null }).project_id ?? null;
  const pinned = Boolean((conversation.settings as { pinned?: boolean }).pinned);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!openSignal) return;
    const rect = trigger.current?.getBoundingClientRect();
    setUp(Boolean(rect && rect.bottom > window.innerHeight - 300));
    setMoving(false);
    setOpen(true);
  }, [openSignal]);

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>("[role=menuitem]")?.focus();
    const close = (e: Event) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open, moving, deleting]);

  const pick = (action: () => void) => {
    setOpen(false);
    setMoving(false);
    setDeleting(false);
    action();
  };

  const item = "flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-hover focus:bg-hover focus:outline-none pointer-coarse:py-3";

  return (
    <div className={`relative ${className}`} ref={box}>
      <button
        ref={trigger}
        type="button"
        aria-label={`Más acciones para ${conversation.title}`}
        aria-haspopup="menu"
        aria-expanded={open}
        title="Más acciones"
        className={`${visible ? "" : "reveal"} mr-1 grid size-7 place-items-center rounded text-muted hover:bg-hover hover:text-fg pointer-coarse:size-9 ${open ? "!opacity-100" : ""}`}
        onClick={(e) => {
          setUp(e.currentTarget.getBoundingClientRect().bottom > window.innerHeight - 260);
          setMoving(false);
          setDeleting(false);
          setOpen(!open);
        }}
      >
        <MoreHorizontal className="size-4" />
      </button>
      {open && (
        <div
          ref={menu}
          role="menu"
          aria-label={`Acciones de ${conversation.title}`}
          className={`toast-in absolute right-1 z-30 ${up ? "bottom-8" : "top-8"} w-56 overflow-hidden rounded-xl border border-border bg-panel py-1 shadow-xl`}
          onKeyDown={(e) => {
            const items = [...(menu.current?.querySelectorAll<HTMLButtonElement>("[role=menuitem]") ?? [])];
            const index = items.indexOf(document.activeElement as HTMLButtonElement);
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              setOpen(false);
            } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const next = (index + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
              items[next]?.focus();
            }
          }}
        >
          {deleting ? (
            <div className="px-3 py-2 text-sm">
              <p className="mb-2">¿Borrar «{conversation.title}»? No se puede deshacer.</p>
              <div className="flex justify-end gap-2">
                <button type="button" role="menuitem" className="btn px-2 py-1 text-xs" onClick={() => setDeleting(false)}>
                  Cancelar
                </button>
                <button type="button" role="menuitem" className="btn px-2 py-1 text-xs border-danger/50 text-danger" onClick={() => pick(onDelete)}>
                  Borrar
                </button>
              </div>
            </div>
          ) : moving ? (
            <>
              <p className="px-3 pb-1 pt-1.5 text-xs font-medium text-muted">Mover a…</p>
              {current !== null && (
                <button type="button" role="menuitem" className={item} onClick={() => pick(() => onMove(null))}>
                  <FolderMinus className="size-4 text-muted" /> Sin proyecto
                </button>
              )}
              {projects
                .filter((p) => p.id !== current)
                .map((p) => (
                  <button key={p.id} type="button" role="menuitem" className={item} onClick={() => pick(() => onMove(p.id))}>
                    <ProjectMark project={p} /> <span className="min-w-0 flex-1 break-words">{p.name}</span>
                  </button>
                ))}
              {projects.length === 0 && <p className="px-3 py-2 text-xs text-muted">Aún no hay proyectos.</p>}
            </>
          ) : (
            <>
              {onPin && (
                <button type="button" role="menuitem" className={item} onClick={() => pick(() => onPin(!pinned))}>
                  {pinned ? <PinOff className="size-4 text-muted" /> : <Pin className="size-4 text-muted" />}
                  {pinned ? "Desfijar" : "Fijar arriba"}
                </button>
              )}
              <button type="button" role="menuitem" className={item} onClick={() => pick(onRename)}>
                <Pencil className="size-4 text-muted" /> Renombrar
                <kbd className="ml-auto text-[10px] text-muted">F2</kbd>
              </button>
              <button type="button" role="menuitem" className={item} onClick={() => setMoving(true)}>
                <Folder className="size-4 text-muted" /> Mover a proyecto…
              </button>
              <button type="button" role="menuitem" className={item} onClick={() => pick(() => onArchive(!conversation.archived))}>
                {conversation.archived ? <ArchiveRestore className="size-4 text-muted" /> : <Archive className="size-4 text-muted" />}
                {conversation.archived ? "Desarchivar" : "Archivar"}
              </button>
              {onExport && (
                <button type="button" role="menuitem" className={item} onClick={() => pick(onExport)}>
                  <FileDown className="size-4 text-muted" /> Copiar como Markdown
                </button>
              )}
              <div className="my-1 border-t border-border" />
              <button type="button" role="menuitem" className={`${item} text-danger`} onClick={() => (confirmDelete ? setDeleting(true) : pick(onDelete))}>
                <Trash2 className="size-4" /> Borrar
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** Campo para renombrar en linea: Intro o salir guarda, Esc cancela, vacio no cambia nada. */
export function RenameInput({
  initial,
  onDone,
  className = "",
}: {
  initial: string;
  onDone: (title: string | null) => void;
  className?: string;
}) {
  const [value, setValue] = useState(initial);
  const done = useRef(false);
  const finish = (title: string | null) => {
    if (done.current) return;
    done.current = true;
    const clean = title?.replace(/\s+/g, " ").trim() ?? "";
    onDone(clean && clean !== initial ? clean : null);
  };
  return (
    <input
      autoFocus
      aria-label="Nuevo nombre de la conversación"
      maxLength={200}
      className={`min-w-0 rounded-md border border-accent bg-panel px-2 py-1 outline-none ${className}`}
      value={value}
      onFocus={(e) => e.currentTarget.select()}
      onChange={(e) => setValue(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          finish(value);
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          finish(null);
        }
      }}
      onBlur={() => finish(value)}
    />
  );
}
