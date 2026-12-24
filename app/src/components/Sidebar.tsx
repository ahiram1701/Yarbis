import { AlarmClock, Archive, Check, Folder, FolderPlus, Ghost, LayoutGrid, MessageSquarePlus, MessageSquareText, Pencil, Pin, Search, Settings, X } from "lucide-react";
import { forwardRef, useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ConversationInfo, ProjectInfo, SearchHit } from "../api/types";
import { fold } from "./ChatSearch";
import { groupByDate, normalize } from "../lib/dates";
import { NotificationsButton } from "./NotificationsButton";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";
import { WakeIndicator } from "./HandsFree";
import { ConversationMenu, RenameInput } from "./ConversationMenu";
import { ProjectMark } from "./ProjectMark";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
export const MOD = isMac ? "⌘" : "Ctrl+";

export const Sidebar = forwardRef<
  HTMLInputElement,
  {
    api: ApiClient;
    projects: ProjectInfo[];
    project: string | null;
    onProject: (id: string | null) => void;
    onCreateProject: (name: string) => void;
    onEditProject: (id: string) => void;
    conversations: ConversationInfo[];
    selected: string | null;
    onSelect: (id: string) => void;
    onNew: () => void;
    /** Chat que no se guarda: se borra al salir de el. */
    onTemporary: () => void;
    onDelete: (id: string) => void;
    onRename: (id: string, title: string) => void;
    onMove: (id: string, projectId: string | null) => void;
    onArchive: (id: string, archived: boolean) => void;
    onPin: (id: string, pinned: boolean) => void;
    /** Conversaciones con una ejecucion en curso (punto animado). */
    running?: ReadonlySet<string>;
    /** Respuestas nuevas que aun no has visto (punto de no leido). */
    unread?: ReadonlySet<string>;
    /** Conversacion que se esta renombrando (F2, menu «⋯» o doble clic). */
    renaming: string | null;
    onRenaming: (id: string | null) => void;
    showArchived: boolean;
    onShowArchived: (show: boolean) => void;
    /** Aun no ha llegado la primera lista: esqueleto en vez de "no hay conversaciones". */
    loading?: boolean;
    onSettings: () => void;
    settingsOpen: boolean;
    /** Galeria de artefactos (todas las conversaciones). */
    onArtifacts?: () => void;
    artifactsOpen?: boolean;
    /** Resultado «en mensajes»: abrir la conversacion buscando ese texto. */
    onOpenHit?: (id: string, query: string) => void;
  }
>(function Sidebar(
  {
    conversations,
    selected,
    onSelect,
    onNew,
    onTemporary,
    onDelete,
    onRename,
    onMove,
    onArchive,
    onPin,
    running = EMPTY,
    unread = EMPTY,
    renaming,
    onRenaming,
    showArchived,
    onShowArchived,
    loading = false,
    onSettings,
    settingsOpen,
    onArtifacts,
    artifactsOpen = false,
    api,
    projects,
    project,
    onProject,
    onCreateProject,
    onEditProject,
    onOpenHit,
  },
  searchRef,
) {
  const appearance = useAppearance();
  const [query, setQuery] = useState("");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [newProject, setNewProject] = useState<string | null>(null);
  const [hits, setHits] = useState<SearchHit[]>([]);

  // Buscar tambien dentro de los mensajes (en el motor), con una pausa al teclear.
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) return setHits([]);
    let stale = false;
    const t = setTimeout(() => {
      api
        .search(q)
        .then((list) => !stale && setHits(list.filter((h) => h.snippet)))
        .catch(() => !stale && setHits([]));
    }, 250);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [api, query]);

  const projectById = useMemo(() => new Map(projects.map((p) => [p.id, p])), [projects]);
  const groups = useMemo(() => {
    const q = normalize(query.trim());
    const list = q ? conversations.filter((c) => normalize(`${c.title} ${c.preview ?? ""}`).includes(q)) : conversations;
    const pinned = list.filter(isPinned);
    const rest = groupByDate(list.filter((c) => !isPinned(c)));
    return pinned.length ? [{ group: "Fijadas", items: pinned }, ...rest] : rest;
  }, [conversations, query]);

  const submitProject = () => {
    const name = newProject?.trim();
    if (name) onCreateProject(name);
    setNewProject(null);
  };

  return (
    <aside className="flex h-full w-80 max-w-[85vw] shrink-0 flex-col border-r border-border bg-sidebar md:w-[var(--sidebar-width,16rem)]">
      <div className="flex items-center justify-between px-4 py-3">
        <span className="flex min-w-0 items-center gap-2 text-lg font-semibold">
          <Avatar size={26} live thinking={running.size > 0} />
          <span className="truncate" data-testid="assistant-name">{appearance.assistant_name}</span>
        </span>
        <div className="flex items-center gap-1">
          <WakeIndicator />
          <NotificationsButton api={api} onOpen={onSelect} />
          <button type="button" aria-label="Chat temporal" title="Chat temporal: no se guarda y se borra al salir" className="btn-icon" onClick={onTemporary}>
            <Ghost className="size-5" />
          </button>
          <button
            type="button"
            aria-label="Crear conversación"
            title={`Nueva conversación (${MOD}N)`}
            className="btn-icon"
            onClick={onNew}
          >
            <MessageSquarePlus className="size-5" />
          </button>
        </div>
      </div>

      <div className="px-3 pb-2">
        <label className="flex items-center gap-2 rounded-md border border-border bg-panel px-2.5 py-1.5 text-sm focus-within:border-accent">
          <Search className="size-4 shrink-0 text-muted" />
          <input
            ref={searchRef}
            type="search"
            aria-label="Buscar conversaciones"
            placeholder={`Buscar (${MOD}K)`}
            className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setQuery("");
                e.currentTarget.blur();
              }
            }}
          />
        </label>
      </div>

      <div className="px-2 pb-2">
        <div className="flex items-center justify-between px-2 py-1 text-xs font-semibold uppercase tracking-wide text-muted">
          Proyectos
          <button
            type="button"
            aria-label="Crear proyecto"
            title="Nuevo proyecto"
            className="grid size-6 place-items-center rounded hover:bg-hover hover:text-fg"
            onClick={() => setNewProject("")}
          >
            <FolderPlus className="size-4" />
          </button>
        </div>
        <nav aria-label="Proyectos" className="space-y-0.5">
          <button
            type="button"
            aria-current={project === null ? "true" : undefined}
            className={`w-full rounded-md px-3 py-1.5 text-left text-sm pointer-coarse:py-2.5 ${project === null ? "bg-hover font-medium" : "hover:bg-hover"}`}
            onClick={() => onProject(null)}
          >
            Todas las conversaciones
          </button>
          {projects.map((p) => (
            <div key={p.id} className={`group flex items-center rounded-md ${p.id === project ? "bg-hover" : "hover:bg-hover"}`}>
              <button
                type="button"
                aria-current={p.id === project ? "true" : undefined}
                className={`block min-w-0 flex-1 px-3 py-1.5 text-left text-sm pointer-coarse:py-2.5 ${p.id === project ? "font-medium" : ""}`}
                onClick={() => onProject(p.id)}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <ProjectMark project={p} />
                  <span className="row-title min-w-0 flex-1">{p.name}</span>
                </span>
              </button>
              <button
                type="button"
                aria-label={`Editar proyecto ${p.name}`}
                title="Editar proyecto"
                className="reveal mr-1 grid size-6 place-items-center rounded text-muted hover:text-fg"
                onClick={() => onEditProject(p.id)}
              >
                <Pencil className="size-3.5" />
              </button>
            </div>
          ))}
          {newProject !== null && (
            <form
              className="flex items-center gap-1 rounded-md bg-panel px-2 py-1"
              onSubmit={(e) => {
                e.preventDefault();
                submitProject();
              }}
            >
              <Folder className="size-4 shrink-0 text-accent" />
              <input
                autoFocus
                aria-label="Nombre del proyecto"
                placeholder="Nombre del proyecto"
                className="min-w-0 flex-1 bg-transparent px-1 py-0.5 text-sm outline-none"
                value={newProject}
                onChange={(e) => setNewProject(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setNewProject(null)}
                onBlur={() => !newProject.trim() && setNewProject(null)}
              />
              <button type="submit" aria-label="Crear" className="grid size-6 place-items-center rounded text-muted hover:text-fg" disabled={!newProject.trim()}>
                <Check className="size-4" />
              </button>
            </form>
          )}
        </nav>
      </div>

      <nav className="flex-1 overflow-y-auto border-t border-border px-2 pb-2" aria-label="Conversaciones" aria-busy={loading}>
        {loading && groups.length === 0 && (
          <div className="space-y-2 px-3 pt-4" aria-hidden data-testid="conversations-skeleton">
            <div className="skeleton h-3 w-16" />
            {[80, 65, 90, 55, 72].map((w) => (
              <div key={w} className="skeleton h-7" style={{ width: `${w}%` }} />
            ))}
          </div>
        )}
        {!loading && groups.length === 0 && (
          <p className="px-3 py-6 text-center text-sm text-muted">
            {query ? "Ninguna conversación coincide." : showArchived ? "No hay conversaciones." : "Aún no hay conversaciones."}
          </p>
        )}
        {groups.map(({ group, items }) => (
          <section key={group} aria-label={group}>
            <h2 className="sticky top-0 z-[1] flex items-center gap-1 bg-sidebar px-3 pb-1 pt-3 text-xs font-medium text-muted">
              {group === "Fijadas" && <Pin aria-hidden className="size-3" />}
              {group}
            </h2>
            <div className="space-y-0.5">
              {items.map((c) =>
                confirming === c.id ? (
                  <div key={c.id} role="group" aria-label={`Confirmar borrado de ${c.title}`} className="flex items-center gap-1 rounded-md bg-danger/10 px-2 py-1.5 text-sm">
                    <span className="row-title min-w-0 flex-1 text-danger">¿Borrar «{c.title}»?</span>
                    <button
                      type="button"
                      aria-label="Sí, borrar"
                      className="grid size-8 place-items-center rounded text-danger hover:bg-danger/20"
                      onClick={() => {
                        setConfirming(null);
                        onDelete(c.id);
                      }}
                    >
                      <Check className="size-4" />
                    </button>
                    <button
                      type="button"
                      aria-label="Cancelar"
                      autoFocus
                      className="grid size-8 place-items-center rounded text-muted hover:bg-hover"
                      onClick={() => setConfirming(null)}
                      onKeyDown={(e) => e.key === "Escape" && setConfirming(null)}
                    >
                      <X className="size-4" />
                    </button>
                  </div>
                ) : renaming === c.id ? (
                  <div key={c.id} className="px-1 py-0.5">
                    <RenameInput
                      initial={c.title}
                      className="w-full text-sm"
                      onDone={(title) => {
                        onRenaming(null);
                        if (title) onRename(c.id, title);
                      }}
                    />
                  </div>
                ) : (
                  <ConversationRow
                    key={c.id}
                    conversation={c}
                    project={projectById.get((c.settings as { project_id?: string }).project_id ?? "")}
                    selected={c.id === selected}
                    running={running.has(c.id)}
                    unread={unread.has(c.id) && c.id !== selected}
                    showPreview={appearance.show_previews && appearance.density !== "compact"}
                    onSelect={() => onSelect(c.id)}
                    onRenaming={() => onRenaming(c.id)}
                    onPin={(pinned) => onPin(c.id, pinned)}
                    onArchive={(archived) => onArchive(c.id, archived)}
                  >
                    {(openSignal) => (
                      <ConversationMenu
                        conversation={c}
                        projects={projects}
                        openSignal={openSignal}
                        className="self-center"
                        onPin={(pinned) => onPin(c.id, pinned)}
                        onRename={() => onRenaming(c.id)}
                        onMove={(projectId) => onMove(c.id, projectId)}
                        onArchive={(archived) => onArchive(c.id, archived)}
                        onDelete={() => setConfirming(c.id)}
                      />
                    )}
                  </ConversationRow>
                ),
              )}
            </div>
          </section>
        ))}
        {query.trim().length >= 2 && hits.length > 0 && (
          <section aria-label="En mensajes" data-testid="message-hits">
            <h2 className="sticky top-0 z-[1] flex items-center gap-1 bg-sidebar px-3 pb-1 pt-3 text-xs font-medium text-muted">
              <MessageSquareText aria-hidden className="size-3" /> En mensajes
            </h2>
            <div className="space-y-0.5">
              {hits.map((h, i) => (
                <button
                  key={`${h.conversation_id}-${i}`}
                  type="button"
                  className="block w-full rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover pointer-coarse:py-2.5"
                  onClick={() => (onOpenHit ? onOpenHit(h.conversation_id, query.trim()) : onSelect(h.conversation_id))}
                >
                  <span className="row-title text-xs text-muted">{h.title}</span>
                  <span className="mt-0.5 line-clamp-2 break-words text-[13px]">
                    <Highlight text={h.snippet} query={query.trim()} />
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}
        <label className="mt-3 flex cursor-pointer items-center justify-between gap-2 px-3 py-2 text-xs text-muted hover:text-fg">
          Mostrar archivadas
          <input type="checkbox" role="switch" className="switch" checked={showArchived} onChange={(e) => onShowArchived(e.target.checked)} />
        </label>
      </nav>

      {onArtifacts && (
        <button
          type="button"
          aria-current={artifactsOpen ? "page" : undefined}
          className={`flex items-center gap-2 border-t border-border px-4 py-3 text-sm hover:bg-hover ${artifactsOpen ? "bg-hover font-medium" : ""}`}
          onClick={onArtifacts}
        >
          <LayoutGrid className="size-4" /> Artefactos
        </button>
      )}
      <button
        type="button"
        aria-current={settingsOpen ? "page" : undefined}
        title={`Ajustes (${MOD},)`}
        className={`flex items-center gap-2 border-t border-border px-4 py-3 text-sm hover:bg-hover ${settingsOpen ? "bg-hover font-medium" : ""}`}
        onClick={onSettings}
      >
        <Settings className="size-4" /> Ajustes
      </button>
    </aside>
  );
});

const EMPTY: ReadonlySet<string> = new Set();

function isPinned(c: ConversationInfo): boolean {
  return Boolean((c.settings as { pinned?: boolean }).pinned);
}

/**
 * Fila de una conversacion. Ojo con Safari: un <button> con display:flex y overflow
 * oculto se dibuja vacio en iPhone, asi que el boton es un bloque y el recorte va dentro.
 */
function ConversationRow({
  conversation: c,
  project,
  selected,
  running,
  unread,
  showPreview,
  onSelect,
  onRenaming,
  onPin,
  onArchive,
  children,
}: {
  onPin: (pinned: boolean) => void;
  onArchive: (archived: boolean) => void;
  conversation: ConversationInfo;
  project: ProjectInfo | undefined;
  selected: boolean;
  running: boolean;
  unread: boolean;
  showPreview: boolean;
  onSelect: () => void;
  onRenaming: () => void;
  children: (openSignal: number) => React.ReactNode;
}) {
  const [openSignal, setOpenSignal] = useState(0);
  const press = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number } | null>(null);
  const longPressed = useRef(false);
  const cancel = () => {
    if (press.current) clearTimeout(press.current.timer);
    press.current = null;
  };
  const preview = showPreview && c.preview ? c.preview : "";
  // Movil: deslizar la fila a la izquierda descubre «Fijar» y «Archivar».
  const SWIPE_OPEN = -136;
  const [offset, setOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x: number; y: number; base: number; horizontal: boolean | null } | null>(null);
  const pinned = Boolean((c.settings as { pinned?: boolean }).pinned);
  const swipeAction = (action: () => void) => {
    setOffset(0);
    action();
  };

  return (
    // Recortar solo mientras se desliza: con un recorte fijo, al abrir el menu (pulsacion
    // larga) el navegador desplazaba esta caja para enfocar la opcion y la fila se corria.
    // overflow-clip (no hidden) ademas impide ese desplazamiento.
    <div className={`relative rounded-md ${offset || dragging ? "overflow-clip" : ""}`}>
    {offset < 0 && (
      <div className="absolute inset-y-0 right-0 flex" data-testid="row-swipe-actions">
        <button
          type="button"
          className="flex w-[68px] flex-col items-center justify-center gap-0.5 bg-accent/80 text-[11px] font-medium text-white"
          onClick={() => swipeAction(() => onPin(!pinned))}
        >
          <Pin className="size-4" /> {pinned ? "Desfijar" : "Fijar"}
        </button>
        <button
          type="button"
          className="flex w-[68px] flex-col items-center justify-center gap-0.5 bg-warn/80 text-[11px] font-medium text-white"
          onClick={() => swipeAction(() => onArchive(!c.archived))}
        >
          <Archive className="size-4" /> {c.archived ? "Recuperar" : "Archivar"}
        </button>
      </div>
    )}
    <div
      className={`group relative flex items-stretch rounded-md ${offset ? "bg-sidebar" : ""} ${selected ? "bg-hover" : "hover:bg-hover"} ${dragging ? "" : "transition-transform duration-200"}`}
      style={offset ? { transform: `translateX(${offset}px)` } : undefined}
      data-testid="conversation-row"
      // Movil: mantener pulsado abre el menu de acciones.
      onTouchStart={(e) => {
        const t = e.touches[0]!;
        drag.current = { x: t.clientX, y: t.clientY, base: offset, horizontal: null };
        longPressed.current = false;
        cancel();
        press.current = {
          x: t.clientX,
          y: t.clientY,
          timer: setTimeout(() => {
            longPressed.current = true;
            navigator.vibrate?.(10);
            setOpenSignal((n) => n + 1);
          }, 500),
        };
      }}
      onTouchMove={(e) => {
        const t = e.touches[0]!;
        if (press.current && Math.hypot(t.clientX - press.current.x, t.clientY - press.current.y) > 10) cancel();
        const d = drag.current;
        if (!d) return;
        const dx = t.clientX - d.x;
        if (d.horizontal === null && Math.hypot(dx, t.clientY - d.y) > 8) d.horizontal = Math.abs(dx) > Math.abs(t.clientY - d.y) * 1.3;
        if (!d.horizontal) return;
        setDragging(true);
        setOffset(Math.max(SWIPE_OPEN - 24, Math.min(0, d.base + dx)));
      }}
      onTouchEnd={(e) => {
        cancel();
        const d = drag.current;
        drag.current = null;
        if (!d?.horizontal) return;
        // El gesto es de la fila: que el cajon no lo tome como «cerrar».
        e.stopPropagation();
        setDragging(false);
        setOffset((o) => (o < SWIPE_OPEN / 2 ? SWIPE_OPEN : 0));
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        setOpenSignal((n) => n + 1);
      }}
    >
      {selected && <span aria-hidden className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent" />}
      {/* Un div con rol de boton (no <button>): Safari de iOS aplica a los botones su
          apariencia nativa y en algunos iPhone el titulo quedaba sin dibujar. */}
      <div
        role="button"
        tabIndex={0}
        aria-current={selected ? "page" : undefined}
        className={`min-w-0 flex-1 cursor-pointer select-none px-3 py-2 text-left text-sm outline-none [-webkit-touch-callout:none] focus-visible:ring-2 focus-visible:ring-accent/60 pointer-coarse:py-2.5 ${c.archived ? "text-muted" : "text-fg"}`}
        title={`${c.title} (doble clic para renombrar)`}
        onClick={(e) => {
          if (longPressed.current) {
            e.preventDefault();
            longPressed.current = false;
            return;
          }
          if (offset) return setOffset(0);
          onSelect();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSelect();
          } else if (e.key === "F2") {
            e.preventDefault();
            onRenaming();
          }
        }}
        onDoubleClick={onRenaming}
      >
        <div className="flex min-w-0 items-center gap-1.5">
          {c.archived && <Archive className="size-3.5 shrink-0" aria-label="Archivada" />}
          {project && <ProjectMark project={project} className="size-3.5" />}
          <span className={`row-title min-w-0 flex-1 ${unread ? "font-semibold" : ""}`} data-testid="conversation-title">
            {c.title || "Sin título"}
          </span>
          {c.next_followup_at && (
            <AlarmClock className="size-3.5 shrink-0 text-muted" aria-label="Con seguimiento" data-testid="row-followup" />
          )}
          {running ? (
            <span className="live-dot shrink-0" role="status" aria-label="Respondiendo" title="Respondiendo…" />
          ) : unread ? (
            <span className="size-2 shrink-0 rounded-full bg-accent" role="status" aria-label="Respuesta nueva" title="Respuesta nueva" />
          ) : null}
        </div>
        {preview && (
          <span className="row-title mt-0.5 text-xs text-muted" data-testid="conversation-preview">
            {preview}
          </span>
        )}
      </div>
      {children(openSignal)}
    </div>
    </div>
  );
}

/** Resalta la primera aparicion de `query` en `text` (sin importar tildes ni mayusculas). */
function Highlight({ text, query }: { text: string; query: string }) {
  const folded = [...text].map((c) => fold(c).charAt(0) || c).join("");
  const at = folded.indexOf(fold(query));
  if (at < 0) return <>{text}</>;
  const chars = [...text];
  const end = at + [...query].length;
  return (
    <>
      {chars.slice(0, at).join("")}
      <mark className="rounded bg-accent/25 px-0.5 text-fg">{chars.slice(at, end).join("")}</mark>
      {chars.slice(end).join("")}
    </>
  );
}
