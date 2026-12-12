import { ArrowUp, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import { MODES, type Mode } from "../api/types";
import { useChat } from "../hooks/useChat";
import { ChangesCard } from "./ChangesCard";
import { MessageView } from "./MessageView";
import { PermissionCard } from "./PermissionCard";

export function ChatView({
  api,
  conversationId,
  defaultMode,
  onActivity,
}: {
  api: ApiClient;
  conversationId: string;
  defaultMode: Mode;
  onActivity: () => void;
}) {
  const chat = useChat(api, conversationId, onActivity);
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const mode = ((chat.conversation?.settings as { mode?: Mode } | undefined)?.mode ?? defaultMode) as Mode;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [chat.state.items, chat.state.permissions]);

  const submit = () => {
    const text = draft.trim();
    if (!text || chat.running) return;
    setDraft("");
    void chat.send(text);
  };

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-3 border-b border-border px-5 py-3">
        <h1 className="truncate font-medium">{chat.conversation?.title ?? "…"}</h1>
        <select
          aria-label="Modo de permisos"
          className="input ml-auto w-auto py-1 text-sm"
          value={mode}
          onChange={(e) => void chat.updateConversation({ mode: e.target.value as Mode })}
          title={MODES.find((m) => m.value === mode)?.hint}
        >
          {MODES.map((m) => (
            <option key={m.value} value={m.value}>
              {m.label}
            </option>
          ))}
        </select>
      </header>

      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-4 px-5 py-6">
          {chat.state.items.length === 0 && (
            <p className="pt-24 text-center text-2xl text-muted">¿En que te ayudo?</p>
          )}
          {chat.state.items.map((item) => (
            <MessageView key={item.key} item={item} />
          ))}
          {chat.state.permissions.map((request) => (
            <PermissionCard
              key={request.request_id}
              request={request}
              onDecide={(allowed, remember) => void chat.decide(request.request_id, allowed, remember)}
            />
          ))}
          {chat.changes && !chat.running && (
            <ChangesCard files={chat.changes.files} onRevert={() => void chat.revert()} />
          )}
          {chat.error && <p className="text-sm text-danger">{chat.error}</p>}
          <div ref={bottom} />
        </div>
      </div>

      <div className="border-t border-border p-4">
        <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-border bg-panel p-2">
          <textarea
            aria-label="Mensaje"
            className="max-h-60 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-2 outline-none"
            placeholder="Escribe a Yarbis…"
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
          />
          {chat.running ? (
            <button type="button" aria-label="Detener" className="btn-icon" onClick={() => void chat.cancel()}>
              <Square className="size-4" />
            </button>
          ) : (
            <button type="button" aria-label="Enviar" className="btn-icon-primary" disabled={!draft.trim()} onClick={submit}>
              <ArrowUp className="size-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
