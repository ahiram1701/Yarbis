import { FileText, Loader2, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ProjectMark } from "./ProjectMark";

const PROJECT_COLORS = ["", "#e0533d", "#d97706", "#ca8a04", "#2f7d4f", "#0e7490", "#2563eb", "#7c4dcc", "#db2777", "#6b7280"];
import type { ApiClient } from "../api/client";
import type { ProjectInfo } from "../api/types";

function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Instrucciones, carpeta de trabajo y ficheros de conocimiento de un proyecto. */
export function ProjectPanel({
  api,
  projectId,
  onClose,
  onChanged,
  onDeleted,
}: {
  api: ApiClient;
  projectId: string;
  onClose: () => void;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const [project, setProject] = useState<ProjectInfo | null>(null);
  const [draft, setDraft] = useState({ name: "", instructions: "", workspace: "", color: "", emoji: "" });
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .getProject(projectId)
      .then((p) => {
        setProject(p);
        setDraft({ name: p.name, instructions: p.instructions, workspace: p.workspace ?? "", color: p.color, emoji: p.emoji });
      })
      .catch((e: unknown) => setStatus(String(e)));
  }, [api, projectId]);

  if (!project) return <div className="p-6 text-muted">{status ?? "Cargando…"}</div>;

  const save = async () => {
    try {
      setProject(await api.patchProject(project.id, draft));
      setStatus("Guardado.");
      onChanged();
    } catch (e) {
      setStatus(String(e));
    }
  };

  const upload = async (files: FileList) => {
    setBusy(true);
    try {
      let current = project;
      for (const file of Array.from(files)) {
        const info = await api.uploadAttachment(file);
        current = await api.addProjectFile(project.id, info.id);
      }
      setProject(current);
      setStatus(null);
    } catch (e) {
      setStatus(String(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`¿Borrar el proyecto ${project.name}? Las conversaciones se conservan.`)) return;
    await api.deleteProject(project.id);
    onDeleted();
  };

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center border-b border-border py-3 pl-12 pr-5 md:px-5">
        <h1 className="font-medium">Proyecto: {project.name}</h1>
        <button type="button" aria-label="Cerrar proyecto" className="btn-icon ml-auto" onClick={onClose}>
          <X className="size-5" />
        </button>
      </header>
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-6 px-5 py-6">
          <label className="field">
            <span>Nombre</span>
            <input className="input" aria-label="Nombre del proyecto" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          </label>
          <fieldset className="field">
            <legend className="mb-1">Marca en la barra lateral</legend>
            <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="Color del proyecto">
              {PROJECT_COLORS.map((color) => (
                <button
                  key={color || "acento"}
                  type="button"
                  role="radio"
                  aria-checked={draft.color === color}
                  aria-label={color ? `Color ${color}` : "Color del acento"}
                  className={`grid size-8 place-items-center rounded-full border-2 ${draft.color === color ? "border-fg" : "border-transparent"}`}
                  onClick={() => setDraft({ ...draft, color })}
                >
                  <span className="size-5 rounded-full" style={{ background: color || "var(--color-accent)" }} />
                </button>
              ))}
              <input
                className="input ml-2 w-20 text-center text-lg"
                aria-label="Emoji del proyecto"
                placeholder="😀"
                maxLength={8}
                value={draft.emoji}
                onChange={(e) => setDraft({ ...draft, emoji: e.target.value.trim() })}
              />
              <span className="ml-1 flex items-center gap-1 text-sm text-muted">
                Vista: <ProjectMark project={draft} /> {draft.name}
              </span>
            </div>
          </fieldset>
          <label className="field">
            <span>Instrucciones (se añaden al prompt de cada conversación del proyecto)</span>
            <textarea
              className="input"
              rows={6}
              aria-label="Instrucciones del proyecto"
              value={draft.instructions}
              onChange={(e) => setDraft({ ...draft, instructions: e.target.value })}
            />
          </label>
          <label className="field">
            <span>Carpeta de trabajo (opcional)</span>
            <input className="input" aria-label="Carpeta del proyecto" value={draft.workspace} onChange={(e) => setDraft({ ...draft, workspace: e.target.value })} />
          </label>
          <div className="flex items-center gap-3">
            <button type="button" className="btn-primary" onClick={() => void save()}>
              Guardar proyecto
            </button>
            {status && <span className="text-sm text-muted">{status}</span>}
          </div>

          <section className="space-y-3">
            <h2 className="section-title">Conocimiento</h2>
            <p className="text-xs text-muted">
              PDF, Word, Excel, texto y código. Si caben, van enteros en el contexto; si no, Yarbis busca en ellos con project_search.
            </p>
            <ul className="space-y-1" aria-label="Ficheros del proyecto">
              {project.files.map((f) => (
                <li key={f.id} className="group flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-hover">
                  <FileText className="size-4 text-muted" />
                  <span className="flex-1 truncate">{f.name}</span>
                  <span className="text-xs text-muted">
                    {size(f.size)}
                    {f.text_chars ? ` · ${f.text_chars.toLocaleString()} caracteres` : ""}
                  </span>
                  <button
                    type="button"
                    aria-label={`Quitar ${f.name}`}
                    className="invisible text-muted hover:text-danger group-hover:visible"
                    onClick={() => void api.removeProjectFile(project.id, f.id).then(setProject)}
                  >
                    <Trash2 className="size-4" />
                  </button>
                </li>
              ))}
              {project.files.length === 0 && <li className="text-sm text-muted">Sin ficheros.</li>}
            </ul>
            <input
              ref={input}
              type="file"
              multiple
              hidden
              aria-label="Añadir ficheros al proyecto"
              onChange={(e) => {
                if (e.target.files) void upload(e.target.files);
                e.target.value = "";
              }}
            />
            <button type="button" className="btn flex items-center gap-2" disabled={busy} onClick={() => input.current?.click()}>
              {busy ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />} Añadir ficheros
            </button>
          </section>

          <button type="button" className="text-sm text-danger hover:underline" onClick={() => void remove()}>
            Borrar proyecto
          </button>
        </div>
      </div>
    </div>
  );
}
