import { ChevronRight, Download, FileCode, Loader2, Wrench, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import { proposedId } from "../lib/automations";
import type { ToolCallView } from "../lib/chat-state";
import { AutomationCard } from "./AutomationCard";

export interface ProducedFile {
  id: string;
  media: string;
  name: string;
}

/** Ficheros que creo `python_exec` ("[fichero] <id> <tipo> <ruta>"). */
export function producedFiles(output: string | undefined): ProducedFile[] {
  if (!output) return [];
  return [...output.matchAll(/^\[fichero\] (\S+) (\S+) (.+)$/gm)].map((m) => ({ id: m[1], media: m[2], name: m[3].trim() }));
}

function ProducedImage({ api, file }: { api: ApiClient; file: ProducedFile }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let current: string | null = null;
    void api.attachmentBlob(file.id).then((blob) => {
      current = URL.createObjectURL(blob);
      setUrl(current);
    });
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [api, file.id]);
  return url ? (
    <img src={url} alt={file.name} className="h-auto max-h-96 w-auto max-w-full rounded-lg border border-border bg-white" data-testid="produced-image" />
  ) : (
    <div className="grid h-40 w-64 place-items-center rounded-lg border border-border text-muted">
      <Loader2 className="size-5 animate-spin" />
    </div>
  );
}

function ProducedFiles({ api, files }: { api: ApiClient; files: ProducedFile[] }) {
  const download = async (file: ProducedFile) => {
    const blob = await api.attachmentBlob(file.id);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = file.name.split("/").pop() ?? file.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };
  return (
    <div className="my-2 flex flex-col items-start gap-2">
      {files
        .filter((f) => f.media.startsWith("image/") && f.media !== "image/svg+xml")
        .map((f) => (
          <ProducedImage key={f.id} api={api} file={f} />
        ))}
      <div className="flex flex-wrap gap-2">
        {files.map((f) => (
          <button
            key={f.id}
            type="button"
            className="flex items-center gap-1.5 rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs hover:bg-hover"
            data-testid="produced-file"
            onClick={() => void download(f)}
          >
            <Download className="size-3.5" /> {f.name}
          </button>
        ))}
      </div>
    </div>
  );
}

function summary(input: Record<string, unknown>): string {
  const first = Object.values(input)[0];
  const text = typeof first === "string" ? first : JSON.stringify(input);
  return text.length > 80 ? `${text.slice(0, 79)}…` : text;
}

function artifactRef(tool: ToolCallView): { id: string; title: string; version: number } | null {
  if (tool.name !== "artifact" || tool.isError || !tool.output) return null;
  try {
    const parsed = JSON.parse(tool.output) as { id?: unknown; title?: unknown; version?: unknown };
    if (typeof parsed.id !== "string") return null;
    return { id: parsed.id, title: String(parsed.title ?? "Artefacto"), version: Number(parsed.version ?? 1) };
  } catch {
    return null;
  }
}

export function ToolCard({ tool, onOpenArtifact, api }: { tool: ToolCallView; onOpenArtifact?: (id: string) => void; api?: ApiClient }) {
  const [open, setOpen] = useState(false);
  const ref = artifactRef(tool);
  if (onOpenArtifact && (ref || (tool.name === "artifact" && tool.status === "running"))) {
    const title = ref?.title ?? String(tool.input.title ?? "Artefacto");
    return (
      <button
        type="button"
        data-testid="artifact-card"
        disabled={!ref}
        onClick={() => ref && onOpenArtifact(ref.id)}
        className="my-2 flex w-full max-w-sm items-center gap-3 rounded-lg border border-border bg-panel px-3 py-2 text-left text-sm hover:bg-hover"
      >
        {ref ? <FileCode className="size-5 text-accent" /> : <Loader2 className="size-5 animate-spin text-muted" />}
        <span className="flex min-w-0 flex-col">
          <span className="truncate font-medium">{title}</span>
          <span className="text-xs text-muted">{ref ? `Artefacto · versión ${ref.version}` : "Escribiendo…"}</span>
        </span>
      </button>
    );
  }
  const automation = tool.name === "automation_propose" && !tool.isError ? proposedId(tool.output) : null;
  if (api && automation) return <AutomationCard api={api} id={automation} />;
  const files = tool.name === "python_exec" || tool.name === "image_generate" ? producedFiles(tool.output) : [];
  return (
    <>
    <div className="my-2 rounded-lg border border-border bg-panel text-sm" data-testid="tool-card">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-hover"
      >
        <ChevronRight className={`size-4 shrink-0 transition-transform ${open ? "rotate-90" : ""}`} />
        {tool.status === "running" ? (
          <Loader2 className="size-4 shrink-0 animate-spin text-muted" />
        ) : tool.status === "error" ? (
          <XCircle className="size-4 shrink-0 text-danger" />
        ) : (
          <Wrench className="size-4 shrink-0 text-muted" />
        )}
        <span className="font-mono font-medium">{tool.name}</span>
        <span className="truncate text-muted">{summary(tool.input)}</span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-border px-3 py-2">
          <pre className="max-h-48 overflow-auto rounded bg-code p-2 text-xs">
            {tool.name === "python_exec" && typeof tool.input.code === "string" ? tool.input.code : JSON.stringify(tool.input, null, 2)}
          </pre>
          {tool.output !== undefined && (
            <pre
              className={`max-h-80 overflow-auto whitespace-pre-wrap rounded bg-code p-2 text-xs ${tool.isError ? "text-danger" : ""}`}
            >
              {tool.output}
            </pre>
          )}
        </div>
      )}
    </div>
    {api && files.length > 0 && <ProducedFiles api={api} files={files} />}
    </>
  );
}
