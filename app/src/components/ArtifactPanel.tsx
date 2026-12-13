import { Check, Copy, Download, Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ApiClient } from "../api/client";
import type { ArtifactDetail } from "../api/types";
import { artifactExtension, htmlDocument, reactDocument, svgDocument } from "../lib/artifact-frame";

const PREVIEWABLE = new Set(["markdown", "html", "svg", "react", "mermaid"]);
let mermaidSeq = 0;

/** Documento del iframe para los tipos que se ejecutan aislados (html, svg, react, mermaid). */
async function frameDocument(kind: string, content: string): Promise<string> {
  if (kind === "html") return htmlDocument(content);
  if (kind === "svg") return svgDocument(content);
  if (kind === "react") {
    const { REACT_MODULES, compileComponent } = await import("../lib/react-runtime");
    return reactDocument(compileComponent(content), REACT_MODULES);
  }
  const mermaid = (await import("mermaid")).default;
  const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
  const { svg } = await mermaid.render(`yarbis-mermaid-${++mermaidSeq}`, content);
  return svgDocument(svg);
}

export function ArtifactPanel({
  api,
  artifactId,
  refresh,
  onClose,
}: {
  api: ApiClient;
  artifactId: string;
  /** Cambia cuando llega una version nueva: recarga la ultima. */
  refresh: number;
  onClose: () => void;
}) {
  const [artifact, setArtifact] = useState<ArtifactDetail | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [view, setView] = useState<"preview" | "code">("preview");
  const [doc, setDoc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => setVersion(null), [artifactId, refresh]);

  useEffect(() => {
    let cancelled = false;
    api
      .getArtifact(artifactId, version ?? undefined)
      .then((a) => !cancelled && (setArtifact(a), setError(null)))
      .catch((e: unknown) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
    };
  }, [api, artifactId, version, refresh]);

  const kind = artifact?.kind.split(":")[0] ?? "";
  const previewable = PREVIEWABLE.has(kind);
  const showCode = view === "code" || !previewable;

  useEffect(() => {
    setDoc(null);
    if (!artifact || showCode || kind === "markdown") return;
    let cancelled = false;
    frameDocument(kind, artifact.content)
      .then((d) => !cancelled && setDoc(d))
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
  }, [artifact, kind, showCode]);

  if (!artifact) {
    return (
      <aside className="grid w-[45%] min-w-[360px] place-items-center border-l border-border text-muted">
        {error ?? <Loader2 className="size-5 animate-spin" />}
      </aside>
    );
  }

  const download = () => {
    const url = URL.createObjectURL(new Blob([artifact.content], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${artifact.title.replace(/[\\/:*?"<>|]+/g, "_")}.${artifactExtension(artifact.kind)}`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const copy = async () => {
    await navigator.clipboard.writeText(artifact.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <aside className="flex w-[45%] min-w-[360px] flex-col border-l border-border bg-panel" aria-label="Artefacto">
      <header className="flex items-center gap-2 border-b border-border px-4 py-2">
        <h2 className="truncate font-medium">{artifact.title}</h2>
        {artifact.versions.length > 1 && (
          <select
            aria-label="Versión del artefacto"
            className="input w-auto py-0.5 text-xs"
            value={artifact.version}
            onChange={(e) => setVersion(Number(e.target.value))}
          >
            {artifact.versions.map((v) => (
              <option key={v} value={v}>
                v{v}
              </option>
            ))}
          </select>
        )}
        <div className="ml-auto flex items-center gap-1">
          {previewable && (
            <div className="mr-2 flex rounded-md border border-border text-xs">
              {(["preview", "code"] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  className={`px-2 py-1 ${view === v ? "bg-hover font-medium" : ""}`}
                  aria-pressed={view === v}
                  onClick={() => setView(v)}
                >
                  {v === "preview" ? "Vista" : "Código"}
                </button>
              ))}
            </div>
          )}
          <button type="button" aria-label="Copiar artefacto" className="btn-icon" onClick={() => void copy()}>
            {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
          </button>
          <button type="button" aria-label="Descargar artefacto" className="btn-icon" onClick={download}>
            <Download className="size-4" />
          </button>
          <button type="button" aria-label="Cerrar artefacto" className="btn-icon" onClick={onClose}>
            <X className="size-4" />
          </button>
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-auto">
        {error && <p className="p-4 text-sm text-danger">{error}</p>}
        {showCode ? (
          <pre className="min-h-full bg-code p-4 text-xs" data-testid="artifact-code">
            <code>{artifact.content}</code>
          </pre>
        ) : kind === "markdown" ? (
          <div className="prose-yarbis p-5">
            <Markdown remarkPlugins={[remarkGfm]}>{artifact.content}</Markdown>
          </div>
        ) : doc ? (
          <iframe
            title={artifact.title}
            sandbox="allow-scripts allow-modals"
            srcDoc={doc}
            className="size-full border-0 bg-white"
            data-testid="artifact-frame"
          />
        ) : (
          !error && (
            <div className="grid h-full place-items-center text-muted">
              <Loader2 className="size-5 animate-spin" />
            </div>
          )
        )}
      </div>
    </aside>
  );
}
