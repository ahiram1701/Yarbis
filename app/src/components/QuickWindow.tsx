import { ExternalLink, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { Mode } from "../api/types";
import { hideQuickWindow, openInMain } from "../lib/desktop";
import { ChatView } from "./ChatView";

/** Ventana rapida del atajo global: una conversacion nueva, encima de todo. */
export function QuickWindow({ api }: { api: ApiClient }) {
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("ask");
  const [model, setModel] = useState<{ provider: string; model: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fresh = useCallback(async () => {
    try {
      const created = await api.createConversation();
      setConversationId(created.id);
    } catch (e) {
      setError(String(e));
    }
  }, [api]);

  useEffect(() => {
    void fresh();
    void api.getSettings().then(({ settings }) => {
      setMode(settings.permissions.mode);
      const provider = settings.providers.find((p) => p.id === settings.default_provider);
      setModel(provider ? { provider: provider.id, model: provider.default_model } : null);
    });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector('[role="dialog"]')) void hideQuickWindow();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [api, fresh]);

  return (
    <div className="flex h-full flex-col" data-testid="quick-window">
      <div className="flex items-center justify-end gap-1 border-b border-border px-2 py-1">
        <button type="button" className="btn-icon" aria-label="Nueva conversación" title="Nueva conversación" onClick={() => void fresh()}>
          <Plus className="size-4" />
        </button>
        <button
          type="button"
          className="btn-icon"
          aria-label="Abrir en Yarbis"
          title="Seguir en la ventana principal"
          disabled={!conversationId}
          onClick={() => conversationId && void openInMain(conversationId)}
        >
          <ExternalLink className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1">
        {error && <p className="p-4 text-sm text-danger">{error}</p>}
        {conversationId && (
          <ChatView key={conversationId} api={api} conversationId={conversationId} defaultMode={mode} defaultModel={model} onActivity={() => {}} escapeCancels={false} />
        )}
      </div>
    </div>
  );
}
