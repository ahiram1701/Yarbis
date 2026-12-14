import { Archive, Check, Folder, FolderPlus, MessageSquarePlus, Pencil, Search, Settings, X } from "lucide-react";
import { forwardRef, useMemo, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ConversationInfo, ProjectInfo } from "../api/types";
import { groupByDate, normalize } from "../lib/dates";
import { NotificationsButton } from "./NotificationsButton";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";
import { ConversationMenu, RenameInput } from "./ConversationMenu";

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
    onDelete: (id: string) => void;
    onRename: (id: string, title: string) => void;
    onMove: (id: string, projectId: string | null) => void;
    onArchive: (id: string, archived: boolean) => void;
    /** Conversacion que se esta renombrando (F2, menu «⋯» o doble clic). */
    renaming: string | null;
    onRenaming: (id: string | null) => void;
    showArchived: boolean;
    onShowArchived: (show: boolean) => void;
    /** Aun no ha llegado la primera lista: esqueleto en vez de "no hay conversaciones". */
    loading?: boolean;
    onSettings: () => void;
    settingsOpen: boolean;
  }
>(function Sidebar(
  {
    conversations,
    selected,
    onSelect,
    onNew,
    onDelete,
    onRename,
    onMove,
    onArchive,
    renaming,
    onRenaming,
    showArchived,
    onShowArchived,
    loading = false,
    onSettings,
    settingsOpen,
    api,
    projects,
    project,
    onProject,
    onCreateProject,
    onEditProject,
  },
  searchRef,
) {
  const appearance = useAppearance();
  const [query, setQuery] = useState("");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [newProject, setNewProject] = useState<string | null>(null);

  const groups = useMemo(() => {
    const q = normalize(query.trim());
    const list = q ? conversations.filter((c) => normalize(c.title).includes(q)) : conversations;
    return groupByDate(list);
  }, [conversations, query]);

  const submitProject = () => {
    const name = newProject?.trim();
    if (name) onCreateProject(name);
    setNewProject(null);
  };

  return (
    <aside className="flex h-full w-72 max-w-[85vw] shrink-0 flex-col border-r border-border bg-sidebar md:w-64">
      <div className="flex items-center justify-between px-4 py-3">
        <span className="flex min-w-0 items-center gap-2 text-lg font-semibold">
          <Avatar size={26} />
          <span className="truncate" data-testid="assistant-name">{appearance.assistant_name}</span>
        </span>
        <div className="flex items-center gap-1">
          <NotificationsButton api={api} onOpen={onSelect} />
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
            className={`w-full rounded-md px-3 py-1.5 text-left text-sm ${project === null ? "bg-hover font-medium" : "hover:bg-hover"}`}
            onClick={() => onProject(null)}
          >
            Todas las conversaciones
          </button>
          {projects.map((p) => (
            <div key={p.id} className={`group flex items-center rounded-md ${p.id === project ? "bg-hover" : "hover:bg-hover"}`}>
              <button
                type="button"
                aria-current={p.id === project ? "true" : undefined}
                className={`flex min-w-0 flex-1 items-center gap-2 px-3 py-1.5 text-left text-sm ${p.id === project ? "font-medium" : ""}`}
                onClick={() => onProject(p.id)}
              >
                <Folder className="size-4 shrink-0 text-accent" />
                <span className="truncate">{p.name}</span>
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
            <h2 className="sticky top-0 z-[1] bg-sidebar px-3 pb-1 pt-3 text-xs font-medium text-muted">{group}</h2>
            <div className="space-y-0.5">
              {items.map((c) =>
                confirming === c.id ? (
                  <div key={c.id} role="group" aria-label={`Confirmar borrado de ${c.title}`} className="flex items-center gap-1 rounded-md bg-danger/10 px-2 py-1.5 text-sm">
                    <span className="min-w-0 flex-1 truncate text-danger">¿Borrar «{c.title}»?</span>
                    <button
                      type="button"
                      aria-label="Sí, borrar"
                      className="grid size-6 place-items-center rounded text-danger hover:bg-danger/20"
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
                      className="grid size-6 place-items-center rounded text-muted hover:bg-hover"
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
                  <div
                    key={c.id}
                    className={`group relative flex items-center rounded-md ${c.id === selected ? "bg-hover" : "hover:bg-hover"}`}
                  >
                    {c.id === selected && <span aria-hidden className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent" />}
                    <button
                      type="button"
                      aria-current={c.id === selected ? "page" : undefined}
                      className={`block min-w-0 flex-1 px-3 py-2 text-left text-sm pointer-coarse:py-2.5 ${c.archived ? "text-muted" : ""}`}
                      title={`${c.title} (doble clic para renombrar)`}
                      onClick={() => onSelect(c.id)}
                      onDoubleClick={() => onRenaming(c.id)}
                    >
                      {/* Safari no dibuja bien un <button> flex con overflow: el boton es un bloque
                          y el recorte con «…» va en un span normal dentro. */}
                      <span className="flex min-w-0 items-center gap-1.5">
                        {c.archived && <Archive className="size-3.5 shrink-0" aria-label="Archivada" />}
                        <span className="block min-w-0 flex-1 overflow-hidden text-ellipsis whitespace-nowrap">{c.title}</span>
                      </span>
                    </button>
                    <ConversationMenu
                      conversation={c}
                      projects={projects}
                      onRename={() => onRenaming(c.id)}
                      onMove={(projectId) => onMove(c.id, projectId)}
                      onArchive={(archived) => onArchive(c.id, archived)}
                      onDelete={() => setConfirming(c.id)}
                    />
                  </div>
                ),
              )}
            </div>
          </section>
        ))}
        <label className="mt-3 flex cursor-pointer items-center gap-2 px-3 py-1 text-xs text-muted hover:text-fg">
          <input type="checkbox" className="accent-[var(--color-accent)]" checked={showArchived} onChange={(e) => onShowArchived(e.target.checked)} />
          Mostrar archivadas
        </label>
      </nav>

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
