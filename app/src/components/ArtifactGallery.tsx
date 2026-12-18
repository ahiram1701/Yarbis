import { Code2, FileCode, FileText, GitBranch, Image as ImageIcon, LayoutGrid, Link2, MessageSquareText, Pencil, Pin, PinOff, Search, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ArtifactInfo } from "../api/types";
import { toast } from "../lib/toast";
import { ArtifactPanel } from "./ArtifactPanel";

const KIND: Record<string, { label: string; icon: typeof FileText }> = {
  markdown: { label: "Documento", icon: FileText },
  code: { label: "Código", icon: Code2 },
  html: { label: "Página", icon: LayoutGrid },
  react: { label: "App", icon: FileCode },
  svg: { label: "Imagen", icon: ImageIcon },
  mermaid: { label: "Diagrama", icon: GitBranch },
};

export function kindInfo(kind: string) {
  const [base, language] = kind.split(":");
  const info = KIND[base ?? ""] ?? { label: "Artefacto", icon: FileCode };
  return { ...info, label: language ? `${info.label} · ${language}` : info.label };
}

/** Todos los artefactos, de todas las conversaciones: buscar, fijar, renombrar, borrar y abrir. */
export function ArtifactGallery({
  api,
  onClose,
  onOpenConversation,
}: {
  api: ApiClient;
  onClose: () => void;
  onOpenConversation: (conversationId: string) => void;
}) {
  const [items, setItems] = useState<ArtifactInfo[] | null>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);

  const load = useCallback(
    (q: string) =>
      api
        .listAllArtifacts(q)
        .then(setItems)
        .catch((e: unknown) => toast.error(e)),
    [api],
  );
  useEffect(() => {
    const timer = setTimeout(() => void load(query), query ? 200 : 0);
    return () => clearTimeout(timer);
  }, [load, query]);

  const patch = async (id: string, body: Parameters<ApiClient["patchArtifact"]>[1]) => {
    try {
      await api.patchArtifact(id, body);
      await load(query);
    } catch (e) {
      toast.error(e);
    }
  };
  const remove = async (item: ArtifactInfo) => {
    if (!window.confirm(`¿Borrar «${item.title}» y todas sus versiones? No se puede deshacer.`)) return;
    try {
      await api.deleteArtifact(item.id);
      if (open === item.id) setOpen(null);
      await load(query);
      toast.success("Artefacto borrado.");
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <div className="flex h-full">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Artefactos">
        <header className="flex items-center gap-3 border-b border-border px-4 py-3 pl-14 md:pl-4">
          <h1 className="text-lg font-medium">Artefactos</h1>
          <label className="relative ml-auto w-full max-w-xs">
            <Search aria-hidden className="pointer-events-none absolute left-2 top-1/2 size-4 -translate-y-1/2 text-muted" />
            <input className="input w-full pl-8" placeholder="Buscar por título o conversación" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Buscar artefactos" />
          </label>
          <button type="button" className="btn-icon" aria-label="Cerrar artefactos" onClick={onClose}>
            <X className="size-4" />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-auto p-4">
          {items === null ? null : items.length === 0 ? (
            <p className="mt-16 text-center text-muted">
              {query ? "Nada coincide con la búsqueda." : "Aún no hay artefactos. Pide a Yarbis un documento, una página, una app o un diagrama."}
            </p>
          ) : (
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3">
              {items.map((item) => {
                const { label, icon: Icon } = kindInfo(item.kind);
                return (
                  <li
                    key={item.id}
                    data-testid="gallery-item"
                    className={`group flex flex-col gap-2 rounded-xl border bg-panel p-3 ${open === item.id ? "border-accent" : "border-border"}`}
                  >
                    <div className="flex items-start gap-2">
                      <Icon className="mt-0.5 size-5 shrink-0 text-accent" />
                      {renaming === item.id ? (
                        <input
                          autoFocus
                          aria-label="Nuevo título"
                          className="input min-w-0 flex-1 py-0.5"
                          defaultValue={item.title}
                          onBlur={(e) => {
                            setRenaming(null);
                            if (e.target.value.trim() && e.target.value !== item.title) void patch(item.id, { title: e.target.value });
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") e.currentTarget.blur();
                            if (e.key === "Escape") setRenaming(null);
                          }}
                        />
                      ) : (
                        <button type="button" className="min-w-0 flex-1 text-left font-medium hover:underline" onClick={() => setOpen(item.id)}>
                          <span className="line-clamp-2">{item.title}</span>
                        </button>
                      )}
                      {item.pinned && <Pin aria-label="Fijado" className="size-3.5 shrink-0 text-accent" />}
                    </div>
                    <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
                      <span>{label}</span>
                      <span>v{item.version}</span>
                      <span>{new Date(item.updated_at).toLocaleDateString("es", { day: "numeric", month: "short" })}</span>
                      {item.shared && (
                        <span className="flex items-center gap-0.5 text-accent">
                          <Link2 className="size-3" /> compartido
                        </span>
                      )}
                    </p>
                    <div className="mt-auto flex items-center gap-0.5">
                      <button
                        type="button"
                        className="flex min-w-0 flex-1 items-center gap-1 truncate text-left text-xs text-muted hover:text-fg"
                        title="Ir a la conversación"
                        onClick={() => onOpenConversation(item.conversation_id)}
                      >
                        <MessageSquareText className="size-3.5 shrink-0" />
                        <span className="truncate">{item.conversation_title ?? "Conversación"}</span>
                      </button>
                      <button type="button" className="btn-icon size-7" aria-label={item.pinned ? "Desfijar" : "Fijar"} title={item.pinned ? "Desfijar" : "Fijar arriba"} onClick={() => void patch(item.id, { pinned: !item.pinned })}>
                        {item.pinned ? <PinOff className="size-3.5" /> : <Pin className="size-3.5" />}
                      </button>
                      <button type="button" className="btn-icon size-7" aria-label="Renombrar" title="Renombrar" onClick={() => setRenaming(item.id)}>
                        <Pencil className="size-3.5" />
                      </button>
                      <button type="button" className="btn-icon size-7 hover:text-danger" aria-label="Borrar" title="Borrar" onClick={() => void remove(item)}>
                        <Trash2 className="size-3.5" />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </section>
      {open && <ArtifactPanel key={open} api={api} artifactId={open} refresh={0} onClose={() => setOpen(null)} />}
    </div>
  );
}
