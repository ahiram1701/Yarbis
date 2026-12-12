import { Brain } from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatItem } from "../lib/chat-state";
import { SubagentCard } from "./SubagentCard";
import { ToolCard } from "./ToolCard";

export function MessageView({ item }: { item: ChatItem }) {
  if (item.kind === "user") {
    return (
      <div className="flex justify-end" data-testid="user-message">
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
        <ToolCard key={tool.id} tool={tool} />
      ))}
      {item.agents?.map((agent) => (
        <SubagentCard key={agent.id} agent={agent} />
      ))}
      {item.streaming && !item.text && !item.tools.length && <span className="animate-pulse text-muted">●</span>}
    </div>
  );
}
