import {
  Check,
  Copy,
  Download,
  ExternalLink,
  FileImage,
  FileSpreadsheet,
  FileText,
  Link2,
  Loader2,
  Maximize2,
  Minimize2,
  Printer,
  Sparkles,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ApiClient } from "../api/client";
import type { ArtifactDetail, ArtifactShare } from "../api/types";
import { connectBridge, type BridgeHandlers } from "../lib/artifact-bridge";
import { artifactExtension, htmlDocument, reactDocument, svgDocument } from "../lib/artifact-frame";
import { isDesktop } from "../lib/desktop";
import { toast } from "../lib/toast";

const PREVIEWABLE = new Set(["markdown", "html", "svg", "react", "mermaid"]);
let mermaidSeq = 0;

/** Documento del iframe para los tipos que se ejecutan aislados (y el SVG, para exportar a PNG). */
async function frameDocument(kind: string, content: string): Promise<{ doc: string; svg?: string }> {
  if (kind === "html") return { doc: htmlDocument(content) };
  if (kind === "svg") return { doc: svgDocument(content), svg: content };
  if (kind === "react") {
    const { compileComponent, modulesFor } = await import("../lib/react-runtime");
    const compiled = compileComponent(content);
    return { doc: reactDocument(compiled, await modulesFor(compiled)) };
  }
  const mermaid = (await import("mermaid")).default;
  const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
  const { svg } = await mermaid.render(`yarbis-mermaid-${++mermaidSeq}`, content);
  return { doc: svgDocument(svg), svg };
}

export function safeName(title: string): string {
  return title.replace(/[\\/:*?"<>|]+/g, "_").trim() || "artefacto";
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Formatos de Office que tienen sentido (lo mismo que comprueba el motor). */
export function officeFormats(kind: string, content: string): ("docx" | "xlsx")[] {
  const [base, language] = kind.split(":");
  const formats: ("docx" | "xlsx")[] = [];
  if (base === "markdown") formats.push("docx");
  const hasTable = /^\s*\|.*\|\s*$\n^\s*\|?\s*:?-{2,}/m.test(content);
  if (language === "csv" || language === "tsv" || (base === "markdown" && hasTable)) formats.push("xlsx");
  return formats;
}

async function svgToPng(svg: string): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("No pude dibujar el SVG"));
      img.src = url;
    });
    const scale = 2;
    const width = image.naturalWidth || 1200;
    const height = image.naturalHeight || 800;
    const canvas = document.createElement("canvas");
    canvas.width = width * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Sin canvas");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Sin PNG"))), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Abre el artefacto en una ventana aparte (Tauri) o en otra pestana (navegador). */
async function openInWindow(id: string, title: string) {
  const url = `${window.location.pathname}?artifact=${encodeURIComponent(id)}`;
  if (isDesktop()) {
    const { WebviewWindow } = await import("@tauri-apps/api/webviewWindow");
    const win = new WebviewWindow(`artifact-${id}-${Date.now()}`, { url, title, width: 1000, height: 760 });
    await new Promise<void>((resolve, reject) => {
      void win.once("tauri://created", () => resolve());
      void win.once("tauri://error", (e) => reject(new Error(String(e.payload))));
    });
    return;
  }
  window.open(url, "_blank");
}

/** Cuerpo del artefacto: vista previa aislada o codigo. Lo usan el panel, la ventana y el enlace publico. */
export function ArtifactBody({
  artifact,
  showCode,
  frameRef,
  onSvg,
  onError,
}: {
  artifact: ArtifactDetail;
  showCode: boolean;
  frameRef?: React.RefObject<HTMLIFrameElement | null>;
  onSvg?: (svg: string | null) => void;
  onError?: (error: string | null) => void;
}) {
  const kind = artifact.kind.split(":")[0] ?? "";
  const [doc, setDoc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setDoc(null);
    setError(null);
    onSvg?.(null);
    if (showCode || kind === "markdown" || !PREVIEWABLE.has(kind)) return;
    let cancelled = false;
    frameDocument(kind, artifact.content)
      .then((d) => {
        if (cancelled) return;
        setDoc(d.doc);
        onSvg?.(d.svg ?? null);
      })
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
    // onSvg es estable para quien lo pasa; no hace falta recalcular por el.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artifact, kind, showCode]);
  useEffect(() => onError?.(error), [error, onError]);

  if (error) return <p className="p-4 text-sm text-danger">{error}</p>;
  if (showCode || !PREVIEWABLE.has(kind))
    return (
      <pre className="artifact-print min-h-full bg-code p-4 text-xs" data-testid="artifact-code">
        <code>{artifact.content}</code>
      </pre>
    );
  if (kind === "markdown")
    return (
      <div className="artifact-print prose-yarbis p-5">
        <Markdown remarkPlugins={[remarkGfm]}>{artifact.content}</Markdown>
      </div>
    );
  if (doc)
    return (
      <iframe
        ref={frameRef}
        title={artifact.title}
        sandbox="allow-scripts allow-modals"
        srcDoc={doc}
        className="size-full border-0 bg-white"
        data-testid="artifact-frame"
      />
    );
  return (
    <div className="grid h-full place-items-center text-muted">
      <Loader2 className="size-5 animate-spin" />
    </div>
  );
}

function MenuItem({ icon: Icon, children, onClick }: { icon: typeof Download; children: ReactNode; onClick: () => void }) {
  return (
    <button type="button" role="menuitem" className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-hover" onClick={onClick}>
      <Icon className="size-4 shrink-0 text-muted" />
      {children}
    </button>
  );
}

export function ArtifactPanel({
  api,
  artifactId,
  refresh,
  onClose,
  standalone = false,
}: {
  api: ApiClient;
  artifactId: string;
  /** Cambia cuando llega una version nueva: recarga la ultima. */
  refresh: number;
  onClose?: () => void;
  /** Ventana propia (?artifact=): ocupa todo, sin cerrar ni abrir en otra ventana. */
  standalone?: boolean;
}) {
  const [artifact, setArtifact] = useState<ArtifactDetail | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [view, setView] = useState<"preview" | "code">("preview");
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [full, setFull] = useState(false);
  const [menu, setMenu] = useState<"export" | "share" | null>(null);
  const [share, setShare] = useState<ArtifactShare | null>(null);
  const [svg, setSvg] = useState<string | null>(null);
  const [askConsent, setAskConsent] = useState<{ resolve: (ok: boolean) => void } | null>(null);
  const frame = useRef<HTMLIFrameElement | null>(null);
  const current = useRef<ArtifactDetail | null>(null);
  current.current = artifact;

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

  // window.yarbis de la app: datos guardados por artefacto y la IA (con permiso la primera vez).
  useEffect(() => {
    const handlers: BridgeHandlers = {
      get: (key) => api.getArtifactData(artifactId, key),
      set: (key, value) => api.putArtifactData(artifactId, key, value),
      delete: (key) => api.deleteArtifactData(artifactId, key),
      keys: () => api.artifactDataKeys(artifactId),
      ask: async (prompt, system) => {
        // Con el panel abierto pudo cambiar el modo (en «Todo permitido» no se pregunta).
        if (!current.current?.ai_allowed && !(await api.getArtifact(artifactId)).ai_allowed) {
          const ok = await new Promise<boolean>((resolve) => setAskConsent({ resolve }));
          setAskConsent(null);
          if (!ok) throw new Error("El usuario no permitió que esta app use la IA");
          const updated = await api.patchArtifact(artifactId, { ai_allowed: true });
          setArtifact((a) => (a ? { ...a, ai_allowed: updated.ai_allowed } : a));
          current.current = updated;
        }
        return api.askFromArtifact(artifactId, prompt, system);
      },
    };
    return connectBridge(() => frame.current, handlers);
  }, [api, artifactId]);

  const onSvg = useCallback((value: string | null) => setSvg(value), []);

  const shell = full || standalone ? "fixed inset-0 z-50 w-full" : "fixed inset-0 z-50 w-full md:static md:z-auto md:w-[45%] md:min-w-[360px] md:border-l";

  if (!artifact) {
    return (
      <aside className={`${shell} grid place-items-center border-border bg-panel text-muted`}>
        {error ?? <Loader2 className="size-5 animate-spin" />}
      </aside>
    );
  }

  const kind = artifact.kind.split(":")[0] ?? "";
  const previewable = PREVIEWABLE.has(kind);
  const showCode = view === "code" || !previewable;
  const office = officeFormats(artifact.kind, artifact.content);

  const run = (action: () => Promise<void> | void) => {
    setMenu(null);
    void Promise.resolve()
      .then(action)
      .catch((e: unknown) => toast.error(e));
  };
  const downloadSource = () =>
    saveBlob(new Blob([artifact.content], { type: "text/plain;charset=utf-8" }), `${safeName(artifact.title)}.${artifactExtension(artifact.kind)}`);
  const print = () => {
    if (frame.current?.contentWindow && !showCode) {
      frame.current.contentWindow.postMessage({ yarbisPrint: true }, "*");
      return;
    }
    document.body.classList.add("printing-artifact");
    window.addEventListener("afterprint", () => document.body.classList.remove("printing-artifact"), { once: true });
    window.print();
  };
  const exportOffice = async (format: "docx" | "xlsx") =>
    saveBlob(await api.exportArtifact(artifact.id, format), `${safeName(artifact.title)}.${format}`);
  const exportPng = async () => {
    if (svg) saveBlob(await svgToPng(svg), `${safeName(artifact.title)}.png`);
  };

  const openShare = async () => {
    setMenu(menu === "share" ? null : "share");
    if (menu !== "share") setShare(await api.artifactShare(artifact.id).catch(() => null));
  };
  const createShare = () =>
    run(async () => {
      const created = await api.shareArtifact(artifact.id);
      setShare(created);
      setArtifact({ ...artifact, shared: true });
      setMenu("share");
      if (created.url) await navigator.clipboard?.writeText(created.url).catch(() => {});
    });
  const stopShare = () =>
    run(async () => {
      await api.unshareArtifact(artifact.id);
      setShare({ shared: false, token: null, url: null });
      setArtifact({ ...artifact, shared: false });
      toast.success("El enlace ya no funciona.");
    });

  const copy = async () => {
    await navigator.clipboard.writeText(artifact.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <aside className={`${shell} flex flex-col border-border bg-panel pt-safe`} aria-label="Artefacto">
      <header className="relative flex items-center gap-2 border-b border-border px-3 py-2">
        <h2 className="min-w-0 truncate font-medium" title={artifact.title}>
          {artifact.title}
        </h2>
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
        <div className="ml-auto flex shrink-0 items-center gap-0.5">
          {previewable && (
            <div className="mr-1 flex rounded-md border border-border text-xs">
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
          <button type="button" aria-label="Copiar artefacto" title="Copiar" className="btn-icon" onClick={() => void copy()}>
            {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
          </button>
          <button
            type="button"
            aria-label="Exportar artefacto"
            title="Descargar o exportar"
            aria-haspopup="menu"
            aria-expanded={menu === "export"}
            className="btn-icon"
            onClick={() => setMenu(menu === "export" ? null : "export")}
          >
            <Download className="size-4" />
          </button>
          <button
            type="button"
            aria-label="Compartir artefacto"
            title="Compartir con un enlace"
            aria-expanded={menu === "share"}
            className={`btn-icon ${artifact.shared ? "text-accent" : ""}`}
            onClick={() => void openShare()}
          >
            <Link2 className="size-4" />
          </button>
          {!standalone && (
            <button
              type="button"
              aria-label="Abrir en una ventana"
              title="Abrir en una ventana aparte"
              className="btn-icon hidden md:grid"
              onClick={() => run(() => openInWindow(artifact.id, artifact.title))}
            >
              <ExternalLink className="size-4" />
            </button>
          )}
          {!standalone && (
            <button
              type="button"
              aria-label={full ? "Salir de pantalla completa" : "Pantalla completa"}
              title={full ? "Salir de pantalla completa" : "Pantalla completa"}
              className="btn-icon hidden md:grid"
              onClick={() => setFull(!full)}
            >
              {full ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
            </button>
          )}
          {onClose && (
            <button type="button" aria-label="Cerrar artefacto" title="Cerrar" className="btn-icon" onClick={onClose}>
              <X className="size-4" />
            </button>
          )}
        </div>
        {menu === "export" && (
          <div role="menu" aria-label="Exportar" className="absolute right-2 top-full z-10 mt-1 w-60 rounded-lg border border-border bg-panel p-1 shadow-lg">
            <MenuItem icon={Download} onClick={() => run(downloadSource)}>
              Descargar (.{artifactExtension(artifact.kind)})
            </MenuItem>
            <MenuItem icon={Printer} onClick={() => run(print)}>
              PDF o imprimir
            </MenuItem>
            {svg && (
              <MenuItem icon={FileImage} onClick={() => run(exportPng)}>
                Imagen PNG
              </MenuItem>
            )}
            {office.includes("docx") && (
              <MenuItem icon={FileText} onClick={() => run(() => exportOffice("docx"))}>
                Word (.docx)
              </MenuItem>
            )}
            {office.includes("xlsx") && (
              <MenuItem icon={FileSpreadsheet} onClick={() => run(() => exportOffice("xlsx"))}>
                Excel (.xlsx)
              </MenuItem>
            )}
          </div>
        )}
        {menu === "share" && (
          <div aria-label="Compartir" className="absolute right-2 top-full z-10 mt-1 w-80 space-y-2 rounded-lg border border-border bg-panel p-3 text-sm shadow-lg">
            {share?.shared ? (
              <>
                {share.url ? (
                  <>
                    <p className="text-muted">Cualquiera con este enlace y acceso a tu red (o tu Tailscale) puede verlo, sin poder cambiarlo.</p>
                    <div className="flex gap-1">
                      <input aria-label="Enlace para compartir" readOnly className="input min-w-0 flex-1 text-xs" value={share.url} onFocus={(e) => e.target.select()} />
                      <button type="button" className="btn shrink-0 px-2" onClick={() => void navigator.clipboard.writeText(share.url ?? "").then(() => toast.success("Enlace copiado."))}>
                        Copiar
                      </button>
                    </div>
                  </>
                ) : (
                  <p className="text-muted">
                    El enlace está creado, pero para abrirlo fuera de este equipo activa el acceso desde el móvil en <strong>Ajustes → Móvil</strong>.
                  </p>
                )}
                <button type="button" className="btn w-full text-danger" onClick={stopShare}>
                  Dejar de compartir
                </button>
              </>
            ) : (
              <>
                <p className="text-muted">Crea un enlace de solo lectura para ver este artefacto desde otro dispositivo.</p>
                <button type="button" className="btn-primary w-full" onClick={createShare}>
                  Crear enlace
                </button>
              </>
            )}
          </div>
        )}
      </header>
      {askConsent && (
        <div role="alert" className="flex flex-wrap items-center gap-2 border-b border-border bg-accent/10 px-3 py-2 text-sm">
          <Sparkles className="size-4 shrink-0 text-accent" />
          <span className="min-w-0 flex-1">Esta app quiere usar la IA de Yarbis (usa tu modelo). ¿La dejas?</span>
          <button type="button" className="btn px-2 py-1" onClick={() => askConsent.resolve(false)}>
            No
          </button>
          <button type="button" className="btn-primary px-2 py-1" onClick={() => askConsent.resolve(true)}>
            Permitir
          </button>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto" onClick={() => menu && setMenu(null)}>
        {error && <p className="p-4 text-sm text-danger">{error}</p>}
        <ArtifactBody artifact={artifact} showCode={showCode} frameRef={frame} onSvg={onSvg} />
      </div>
    </aside>
  );
}
