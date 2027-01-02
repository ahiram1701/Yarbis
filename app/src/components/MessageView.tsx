import { Brain, FileText, GitBranch, Pencil, RotateCcw, Share } from "lucide-react";
import { isValidElement, useState, type ReactNode } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ApiClient } from "../api/client";
import { timeLabel, type ChatItem } from "../lib/chat-state";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";
import { CopyButton } from "./CopyButton";
import { SubagentCard } from "./SubagentCard";
import { ToolCard } from "./ToolCard";
import { FollowupMarker } from "./Followups";
import { parseAutomation } from "../lib/automations";
import { isSilentAnswer, parseTrigger } from "../lib/followups";
import { citedNumbers, hostOf, linkCitations, parseSources } from "../lib/citations";

export function MessageView({
  item,
  onOpenArtifact,
  showIdentity = false,
  onRegenerate,
  onEdit,
  onFork,
  searchOutputs = [],
  api,
}: {
  api?: ApiClient;
  item: ChatItem;
  /** Resultados de `web_search` de todo el turno (las citas [n] pueden estar en otro item). */
  searchOutputs?: (string | undefined)[];
  /** Solo en tu ultimo mensaje, sin nada ejecutandose: cambiar el texto y volver a pedir. */
  onEdit?: (text: string) => void;
  /** Al final de cada turno terminado: seguir desde aqui en otra conversacion. */
  onFork?: () => void;
  /** Solo en la ultima respuesta, cuando no hay nada ejecutandose. */
  onRegenerate?: () => void;
  onOpenArtifact?: (id: string) => void;
  /** Primer mensaje del asistente tras uno del usuario: avatar y nombre encima. */
  showIdentity?: boolean;
}) {
  const { assistant_name: name, message_style } = useAppearance();
  const [editing, setEditing] = useState(false);
  if (item.kind === "user" && editing && onEdit) {
    return <EditBox initial={item.text} onCancel={() => setEditing(false)} onSave={(text) => (setEditing(false), onEdit(text))} />;
  }
  const trigger = item.kind === "user" ? parseTrigger(item.text) : null;
  if (trigger) return <FollowupMarker label={trigger.label} instruction={trigger.instruction} />;
  const automation = item.kind === "user" ? parseAutomation(item.text) : null;
  if (automation) return <FollowupMarker label={automation.name} instruction={automation.instruction} />;
  if (item.kind === "assistant" && item.text && isSilentAnswer(item.text) && !item.thinking) return null;
  if (item.kind === "user") {
    // Estilo documento: sin burbuja, a todo el ancho y con una linea del acento.
    const doc = message_style === "document";
    return (
      <div className={`msg-in group flex flex-col gap-1 ${doc ? "items-stretch" : "items-end"}`} data-testid="user-message">
        {item.attachments && (
          <div className="flex max-w-[80%] flex-wrap justify-end gap-2">
            {item.attachments.map((a, i) =>
              a.image ? (
                <img key={i} src={a.image} alt={a.name} className="max-h-48 rounded-lg border border-border" />
              ) : (
                <span key={i} className="flex items-center gap-1 rounded-lg border border-border bg-panel px-2 py-1 text-xs" data-testid="attachment-chip">
                  <FileText className="size-4" /> {a.name}
                </span>
              ),
            )}
          </div>
        )}
        {doc ? (
          <div data-search-text className="min-w-0 whitespace-pre-wrap break-words border-l-2 border-accent/70 py-0.5 pl-3 font-medium">{item.text}</div>
        ) : (
          <div data-search-text className="max-w-[80%] whitespace-pre-wrap break-words rounded-2xl bg-user px-4 py-2">{item.text}</div>
        )}
        <div className={`flex items-center gap-0.5 ${doc ? "" : "justify-end"}`}>
          {item.at && <time className="reveal px-1 text-[11px] text-muted" dateTime={item.at}>{timeLabel(item.at)}</time>}
          <CopyButton text={item.text} label="Copiar mensaje" className="reveal shrink-0" />
          {onEdit && <ActionButton label="Editar mensaje" icon={Pencil} onClick={() => setEditing(true)} />}
        </div>
      </div>
    );
  }
  if (item.kind === "notice") {
    return (
      <div
        role={item.tone === "error" ? "alert" : undefined}
        className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${item.tone === "error" ? "border border-danger/30 bg-danger/10 text-danger" : "text-muted"}`}
      >
        <span className="min-w-0 flex-1 break-words">{item.tone === "error" ? `No se pudo completar la respuesta: ${item.text}` : item.text}</span>
        {onRegenerate && (
          <button type="button" className="btn shrink-0 border-danger/40 px-2 py-1 text-xs text-fg" onClick={onRegenerate}>
            <RotateCcw className="mr-1 inline size-3.5" />
            Reintentar
          </button>
        )}
      </div>
    );
  }
  const sources = parseSources([...searchOutputs, ...item.tools.filter((t) => t.name === "web_search").map((t) => t.output)]);
  const cited = citedNumbers(item.text)
    .map((n) => sources.get(n))
    .filter((x) => x !== undefined);
  return (
    <div className="msg-in group max-w-none" data-testid="assistant-message">
      {showIdentity && (
        <div className="mb-1 flex items-center gap-2 text-sm font-medium text-muted">
          <Avatar size={20} thinking={item.streaming} speaking={item.streaming && item.text.length > 0} />
          {name}
        </div>
      )}
      {item.thinking && (
        <details className="mb-2 text-sm text-muted">
          <summary className="flex cursor-pointer items-center gap-1">
            <Brain className="size-4" /> Razonamiento
          </summary>
          <p className="mt-1 whitespace-pre-wrap border-l-2 border-border pl-3">{item.thinking}</p>
        </details>
      )}
      {item.text && (
        <div className="prose-yarbis" data-search-text>
          <Markdown remarkPlugins={[remarkGfm]} components={MARKDOWN}>
            {linkCitations(item.text, sources)}
          </Markdown>
        </div>
      )}
      {!item.streaming && cited.length > 0 && (
        <details className="sources mt-2 text-sm" data-testid="sources">
          <summary className="cursor-pointer text-muted">
            {cited.length === 1 ? "1 fuente" : `${cited.length} fuentes`}: {[...new Set(cited.map((c) => hostOf(c.url)))].slice(0, 3).join(", ")}
          </summary>
          <ol className="mt-1 space-y-1">
            {cited.map((c) => (
              <li key={c.n} className="flex gap-2">
                <span className="text-muted">[{c.n}]</span>
                <a href={c.url} target="_blank" rel="noreferrer" className="min-w-0 truncate text-accent hover:underline" title={c.url}>
                  {c.title} <span className="text-muted">· {hostOf(c.url)}</span>
                </a>
              </li>
            ))}
          </ol>
        </details>
      )}
      {item.tools.map((tool) => (
        <ToolCard key={tool.id} tool={tool} onOpenArtifact={onOpenArtifact} api={api} />
      ))}
      {item.agents?.map((agent) => (
        <SubagentCard key={agent.id} agent={agent} />
      ))}
      {item.streaming && !item.text && !item.tools.length && (
        <span className="typing" role="status" aria-label={`${name} está escribiendo`}>
          <span />
          <span />
          <span />
        </span>
      )}
      {!item.streaming && (item.text || onRegenerate || onFork) && (
        <div className="mt-1 flex items-center gap-0.5">
          {item.text && <CopyButton text={item.text} label="Copiar respuesta" className="reveal" />}
          {item.text && canShare() && <ActionButton label="Compartir respuesta" icon={Share} onClick={() => void share(item.text)} />}
          {onRegenerate && <RegenerateButton onClick={onRegenerate} className="reveal" />}
          {onFork && <ActionButton label="Continuar en otra conversación" icon={GitBranch} onClick={onFork} />}
          {item.at && <time className="reveal px-1 text-[11px] text-muted" dateTime={item.at}>{timeLabel(item.at)}</time>}
        </div>
      )}
    </div>
  );
}

function canShare(): boolean {
  return typeof navigator !== "undefined" && typeof navigator.share === "function" && window.matchMedia?.("(pointer: coarse)").matches;
}

async function share(text: string) {
  try {
    await navigator.share({ text });
  } catch {
    // Cancelado por el usuario.
  }
}

function ActionButton({ label, icon: Icon, onClick }: { label: string; icon: typeof Pencil; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="reveal grid size-7 shrink-0 place-items-center rounded-md text-muted hover:bg-hover hover:text-fg pointer-coarse:size-9"
      onClick={onClick}
    >
      <Icon className="size-3.5" />
    </button>
  );
}

/** Editor en linea de tu ultimo mensaje. */
function EditBox({ initial, onSave, onCancel }: { initial: string; onSave: (text: string) => void; onCancel: () => void }) {
  const [text, setText] = useState(initial);
  const save = () => text.trim() && text.trim() !== initial.trim() ? onSave(text) : onCancel();
  return (
    <div className="flex flex-col items-end gap-2" data-testid="edit-message">
      <textarea
        aria-label="Editar mensaje"
        className="input min-h-20 w-full max-w-[min(100%,40rem)] resize-y"
        value={text}
        autoFocus
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") onCancel();
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) save();
        }}
      />
      <div className="flex gap-2">
        <button type="button" className="btn" onClick={onCancel}>
          Cancelar
        </button>
        <button type="button" className="btn-primary" disabled={!text.trim()} onClick={save}>
          Enviar de nuevo
        </button>
      </div>
    </div>
  );
}

function RegenerateButton({ onClick, label = "Regenerar respuesta", className = "" }: { onClick: () => void; label?: string; className?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`grid size-7 shrink-0 place-items-center rounded-md text-muted hover:bg-hover hover:text-fg pointer-coarse:size-9 ${className}`}
      onClick={onClick}
    >
      <RotateCcw className="size-3.5" />
    </button>
  );
}

/** Texto plano de los hijos de un nodo de Markdown (para copiar el codigo). */
function plain(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(plain).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return plain(node.props.children);
  return "";
}

/** Bloques de codigo con el lenguaje y un boton de copiar siempre a mano. */
const MARKDOWN: Components = {
  a({ href, title, children }) {
    const text = plain(children);
    if (/^\[\d+\]$/.test(text)) {
      return (
        <a href={href} title={title ? `${title} · ${hostOf(href ?? "")}` : href} target="_blank" rel="noreferrer" className="citation">
          {text.slice(1, -1)}
        </a>
      );
    }
    return (
      <a href={href} title={title} target="_blank" rel="noreferrer">
        {children}
      </a>
    );
  },
  pre({ children }) {
    const code = isValidElement<{ className?: string; children?: ReactNode }>(children) ? children : null;
    const language = /language-([\w+#-]+)/.exec(code?.props.className ?? "")?.[1] ?? "";
    const text = plain(code?.props.children ?? children).replace(/\n$/, "");
    return (
      <div className="code-block my-2 overflow-hidden rounded-lg border border-border bg-code" data-testid="code-block">
        <div className="flex items-center justify-between border-b border-border px-3 py-0.5 text-xs text-muted">
          <span>{language || "código"}</span>
          <CopyButton text={text} label="Copiar código" />
        </div>
        <pre className="!m-0 !rounded-none !border-0 overflow-x-auto">{children}</pre>
      </div>
    );
  },
};
