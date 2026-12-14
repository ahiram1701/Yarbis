import { Brain, FileText, RotateCcw } from "lucide-react";
import { isValidElement, type ReactNode } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatItem } from "../lib/chat-state";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";
import { CopyButton } from "./CopyButton";
import { SubagentCard } from "./SubagentCard";
import { ToolCard } from "./ToolCard";

export function MessageView({
  item,
  onOpenArtifact,
  showIdentity = false,
  onRegenerate,
}: {
  item: ChatItem;
  /** Solo en la ultima respuesta, cuando no hay nada ejecutandose. */
  onRegenerate?: () => void;
  onOpenArtifact?: (id: string) => void;
  /** Primer mensaje del asistente tras uno del usuario: avatar y nombre encima. */
  showIdentity?: boolean;
}) {
  const { assistant_name: name, message_style } = useAppearance();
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
          <div className="flex max-w-full items-start gap-1">
            <div className="min-w-0 flex-1 whitespace-pre-wrap break-words border-l-2 border-accent/70 py-0.5 pl-3 font-medium">{item.text}</div>
            <CopyButton text={item.text} label="Copiar mensaje" className="reveal shrink-0" />
          </div>
        ) : (
          <div className="flex max-w-full items-center justify-end gap-1">
            <CopyButton text={item.text} label="Copiar mensaje" className="reveal shrink-0" />
            <div className="max-w-[80%] whitespace-pre-wrap break-words rounded-2xl bg-user px-4 py-2">{item.text}</div>
          </div>
        )}
      </div>
    );
  }
  if (item.kind === "notice") {
    return (
      <div className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${item.tone === "error" ? "bg-danger/10 text-danger" : "text-muted"}`}>
        <span className="min-w-0 flex-1">{item.text}</span>
        {onRegenerate && <RegenerateButton onClick={onRegenerate} label="Reintentar" />}
      </div>
    );
  }
  return (
    <div className="msg-in group max-w-none" data-testid="assistant-message">
      {showIdentity && (
        <div className="mb-1 flex items-center gap-2 text-sm font-medium text-muted">
          <Avatar size={20} thinking={item.streaming} />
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
        <div className="prose-yarbis">
          <Markdown remarkPlugins={[remarkGfm]} components={MARKDOWN}>
            {item.text}
          </Markdown>
        </div>
      )}
      {item.tools.map((tool) => (
        <ToolCard key={tool.id} tool={tool} onOpenArtifact={onOpenArtifact} />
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
      {!item.streaming && (item.text || onRegenerate) && (
        <div className="mt-1 flex gap-0.5">
          {item.text && <CopyButton text={item.text} label="Copiar respuesta" className="reveal" />}
          {onRegenerate && <RegenerateButton onClick={onRegenerate} className="reveal" />}
        </div>
      )}
    </div>
  );
}

function RegenerateButton({ onClick, label = "Regenerar respuesta", className = "" }: { onClick: () => void; label?: string; className?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`grid size-7 shrink-0 place-items-center rounded-md text-muted hover:bg-hover hover:text-fg ${className}`}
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
