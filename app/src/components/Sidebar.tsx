import { MessageSquarePlus, Settings, Trash2 } from "lucide-react";
import type { ConversationInfo } from "../api/types";

export function Sidebar({
  conversations,
  selected,
  onSelect,
  onNew,
  onDelete,
  onSettings,
}: {
  conversations: ConversationInfo[];
  selected: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onSettings: () => void;
}) {
  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-border bg-sidebar">
      <div className="flex items-center justify-between px-4 py-3">
        <span className="text-lg font-semibold">Yarbis</span>
        <button type="button" aria-label="Crear conversacion" className="btn-icon" onClick={onNew}>
          <MessageSquarePlus className="size-5" />
        </button>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2" aria-label="Conversaciones">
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
