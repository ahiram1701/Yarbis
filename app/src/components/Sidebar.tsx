import { Folder, FolderPlus, MessageSquarePlus, Pencil, Settings, Trash2 } from "lucide-react";
import type { ApiClient } from "../api/client";
import type { ConversationInfo, ProjectInfo } from "../api/types";
import { NotificationsButton } from "./NotificationsButton";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";

export function Sidebar({
  conversations,
  selected,
  onSelect,
  onNew,
  onDelete,
  onSettings,
  api,
  projects,
  project,
  onProject,
  onNewProject,
  onEditProject,
}: {
  api: ApiClient;
  projects: ProjectInfo[];
  project: string | null;
  onProject: (id: string | null) => void;
  onNewProject: () => void;
  onEditProject: (id: string) => void;
  conversations: ConversationInfo[];
  selected: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onSettings: () => void;
}) {
  const appearance = useAppearance();
  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-border bg-sidebar">
      <div className="flex items-center justify-between px-4 py-3">
        <span className="flex min-w-0 items-center gap-2 text-lg font-semibold">
          <Avatar size={26} />
          <span className="truncate" data-testid="assistant-name">{appearance.assistant_name}</span>
        </span>
        <div className="flex items-center gap-1">
          <NotificationsButton api={api} onOpen={onSelect} />
          <button type="button" aria-label="Crear conversacion" className="btn-icon" onClick={onNew}>
            <MessageSquarePlus className="size-5" />
          </button>
        </div>
      </div>
      <div className="px-2 pb-2">
        <div className="flex items-center justify-between px-2 py-1 text-xs uppercase tracking-wide text-muted">
          Proyectos
          <button type="button" aria-label="Crear proyecto" className="hover:text-fg" onClick={onNewProject}>
            <FolderPlus className="size-4" />
          </button>
        </div>
        <nav aria-label="Proyectos" className="space-y-0.5">
          <button
            type="button"
            className={`w-full rounded-md px-3 py-1.5 text-left text-sm ${project === null ? "bg-hover" : "hover:bg-hover"}`}
            onClick={() => onProject(null)}
          >
            Todas las conversaciones
          </button>
          {projects.map((p) => (
            <div key={p.id} className={`group flex items-center rounded-md ${p.id === project ? "bg-hover" : "hover:bg-hover"}`}>
              <button type="button" className="flex flex-1 items-center gap-2 truncate px-3 py-1.5 text-left text-sm" onClick={() => onProject(p.id)}>
                <Folder className="size-4 shrink-0 text-accent" /> {p.name}
              </button>
              <button type="button" aria-label={`Editar proyecto ${p.name}`} className="invisible px-2 text-muted group-hover:visible" onClick={() => onEditProject(p.id)}>
                <Pencil className="size-3.5" />
              </button>
            </div>
          ))}
        </nav>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto border-t border-border px-2 pt-2" aria-label="Conversaciones">
        {conversations.map((c) => (
          <div
            key={c.id}
            className={`group flex items-center rounded-md ${c.id === selected ? "bg-hover" : "hover:bg-hover"}`}
          >
            <button type="button" className="flex-1 truncate px-3 py-2 text-left text-sm" onClick={() => onSelect(c.id)}>
              {c.title}
            </button>
            <button
              type="button"
              aria-label={`Borrar ${c.title}`}
              className="invisible px-2 text-muted hover:text-danger group-hover:visible"
              onClick={() => onDelete(c.id)}
            >
              <Trash2 className="size-4" />
            </button>
          </div>
        ))}
      </nav>
      <button type="button" className="flex items-center gap-2 border-t border-border px-4 py-3 text-sm hover:bg-hover" onClick={onSettings}>
        <Settings className="size-4" /> Ajustes
      </button>
    </aside>
  );
}
