import { Bot, CheckCircle2, ChevronRight, Loader2 } from "lucide-react";
import { useState } from "react";
import type { SubagentView } from "../lib/chat-state";

export function SubagentCard({ agent }: { agent: SubagentView }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="my-2 rounded-lg border border-border bg-panel text-sm" data-testid="subagent-card">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-hover">
        <ChevronRight className={`size-4 shrink-0 transition-transform ${open ? "rotate-90" : ""}`} />
        {agent.status === "running" ? (
          <Loader2 className="size-4 shrink-0 animate-spin text-muted" />
        ) : (
          <CheckCircle2 className="size-4 shrink-0 text-ok" />
        )}
        <Bot className="size-4 shrink-0 text-accent" />
        <span className="font-medium">{agent.type}</span>
        <span className="truncate text-muted">{agent.task}</span>
        {agent.tools.length > 0 && <span className="ml-auto shrink-0 text-xs text-muted">{agent.tools.length} herramientas</span>}
      </button>
      {open && (
        <div className="space-y-2 border-t border-border px-3 py-2">
          {agent.tools.length > 0 && <p className="font-mono text-xs text-muted">{agent.tools.join(" → ")}</p>}
          <p className="whitespace-pre-wrap">{agent.text || "…"}</p>
        </div>
      )}
    </div>
  );
}
