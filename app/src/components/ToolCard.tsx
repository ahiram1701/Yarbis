import { ChevronRight, FileCode, Loader2, Wrench, XCircle } from "lucide-react";
import { useState } from "react";
import type { ToolCallView } from "../lib/chat-state";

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

export function ToolCard({ tool, onOpenArtifact }: { tool: ToolCallView; onOpenArtifact?: (id: string) => void }) {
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
          <span className="text-xs text-muted">{ref ? `Artefacto · version ${ref.version}` : "Escribiendo…"}</span>
        </span>
      </button>
    );
  }
  return (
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
          <pre className="max-h-48 overflow-auto rounded bg-code p-2 text-xs">{JSON.stringify(tool.input, null, 2)}</pre>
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
  );
}
