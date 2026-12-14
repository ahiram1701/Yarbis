import { Archive, ArchiveRestore, Folder, FolderMinus, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ConversationInfo, ProjectInfo } from "../api/types";

/** Menu «⋯» de una conversacion: renombrar, mover a un proyecto, archivar y borrar. */
export function ConversationMenu({
  conversation,
  projects,
  onRename,
  onMove,
  onArchive,
  onDelete,
}: {
  conversation: ConversationInfo;
  projects: ProjectInfo[];
  onRename: () => void;
  onMove: (projectId: string | null) => void;
  onArchive: (archived: boolean) => void;
  onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [moving, setMoving] = useState(false);
  const [up, setUp] = useState(false); // cerca del borde inferior: se abre hacia arriba
  const box = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const current = (conversation.settings as { project_id?: string | null }).project_id ?? null;

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>("[role=menuitem]")?.focus();
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open, moving]);

  const pick = (action: () => void) => {
    setOpen(false);
    setMoving(false);
    action();
  };

  const item = "flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-hover focus:bg-hover focus:outline-none";

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        aria-label={`Más acciones para ${conversation.title}`}
        aria-haspopup="menu"
        aria-expanded={open}
        title="Más acciones"
        className={`reveal mr-1 grid size-7 place-items-center rounded text-muted hover:bg-hover hover:text-fg ${open ? "!opacity-100" : ""}`}
        onClick={(e) => {
          setUp(e.currentTarget.getBoundingClientRect().bottom > window.innerHeight - 260);
          setMoving(false);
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
          {moving ? (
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
                    <Folder className="size-4 text-accent" /> <span className="truncate">{p.name}</span>
                  </button>
                ))}
              {projects.length === 0 && <p className="px-3 py-2 text-xs text-muted">Aún no hay proyectos.</p>}
            </>
          ) : (
            <>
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
              <div className="my-1 border-t border-border" />
              <button type="button" role="menuitem" className={`${item} text-danger`} onClick={() => pick(onDelete)}>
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
