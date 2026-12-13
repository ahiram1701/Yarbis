import { Brain, FileText } from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatItem } from "../lib/chat-state";
import { useAppearance } from "../hooks/useAppearance";
import { Avatar } from "./Avatar";
import { SubagentCard } from "./SubagentCard";
import { ToolCard } from "./ToolCard";

export function MessageView({
  item,
  onOpenArtifact,
  showIdentity = false,
}: {
  item: ChatItem;
  onOpenArtifact?: (id: string) => void;
  /** Primer mensaje del asistente tras uno del usuario: avatar y nombre encima. */
  showIdentity?: boolean;
}) {
  const { assistant_name: name } = useAppearance();
  if (item.kind === "user") {
    return (
      <div className="flex flex-col items-end gap-1" data-testid="user-message">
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
        <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl bg-user px-4 py-2">{item.text}</div>
      </div>
    );
  }
  if (item.kind === "notice") {
    return (
      <div className={`rounded-lg px-3 py-2 text-sm ${item.tone === "error" ? "bg-danger/10 text-danger" : "text-muted"}`}>
        {item.text}
      </div>
    );
  }
  return (
    <div className="max-w-none" data-testid="assistant-message">
      {showIdentity && (
        <div className="mb-1 flex items-center gap-2 text-sm font-medium text-muted">
          <Avatar size={20} />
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
          <Markdown remarkPlugins={[remarkGfm]}>{item.text}</Markdown>
        </div>
      )}
      {item.tools.map((tool) => (
        <ToolCard key={tool.id} tool={tool} onOpenArtifact={onOpenArtifact} />
      ))}
      {item.agents?.map((agent) => (
        <SubagentCard key={agent.id} agent={agent} />
      ))}
      {item.streaming && !item.text && !item.tools.length && <span className="animate-pulse text-muted">●</span>}
    </div>
  );
}
