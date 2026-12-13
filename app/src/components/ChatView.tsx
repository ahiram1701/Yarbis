import { ArrowUp, FileText, Loader2, Paperclip, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import { MODES, type AttachmentInfo, type Mode } from "../api/types";
import type { UserAttachment } from "../lib/chat-state";
import { useAppearance } from "../hooks/useAppearance";
import { useChat } from "../hooks/useChat";
import { ArtifactPanel } from "./ArtifactPanel";
import { ChangesCard } from "./ChangesCard";
import { MessageView } from "./MessageView";
import { Avatar } from "./Avatar";
import { ModelPicker } from "./ModelPicker";
import { PermissionCard } from "./PermissionCard";

export function ChatView({
  api,
  conversationId,
  defaultMode,
  defaultModel,
  onActivity,
}: {
  api: ApiClient;
  conversationId: string;
  defaultMode: Mode;
  /** Proveedor y modelo por defecto (Ajustes), para "Por defecto (…)". */
  defaultModel: { provider: string; model: string } | null;
  onActivity: () => void;
}) {
  const chat = useChat(api, conversationId, onActivity);
  const appearance = useAppearance();
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<{ id: string; view: UserAttachment }[]>([]);
  const [uploading, setUploading] = useState(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const [artifact, setArtifact] = useState<{ id: string; refresh: number } | null>(null);
  const latest = chat.state.artifact;

  useEffect(() => {
    if (latest) setArtifact({ id: latest.id, refresh: latest.version });
  }, [latest]);

  const readPreview = (file: File) =>
    new Promise<string | undefined>((resolve) => {
      if (!file.type.startsWith("image/")) return resolve(undefined);
      const reader = new FileReader();
      reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : undefined);
      reader.onerror = () => resolve(undefined);
      reader.readAsDataURL(file);
    });

  const attach = async (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      setUploading((n) => n + 1);
      try {
        const [info, image]: [AttachmentInfo, string | undefined] = await Promise.all([api.uploadAttachment(file), readPreview(file)]);
        setPending((list) => [...list, { id: info.id, view: { name: info.name, mediaType: info.media_type, ...(image ? { image } : {}) } }]);
      } catch (e) {
        chat.setError(`${file.name}: ${String(e)}`);
      } finally {
        setUploading((n) => n - 1);
      }
    }
  };
  const convSettings = (chat.conversation?.settings ?? {}) as { mode?: Mode; provider?: string | null; model?: string | null };
  const mode = (convSettings.mode ?? defaultMode) as Mode;
  const ownModel =
    convSettings.model ? { provider: convSettings.provider ?? defaultModel?.provider ?? "", model: convSettings.model } : null;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [chat.state.items, chat.state.permissions]);

  const submit = () => {
    const text = draft.trim();
    if (!text || chat.running || uploading) return;
    setDraft("");
    const attachments = pending;
    setPending([]);
    void chat.send(text, attachments);
  };

  return (
    <div className="flex h-full">
    <div className="flex min-w-0 flex-1 flex-col">
      {/* En movil: el titulo en su propia fila (junto al boton de menu) y los selectores debajo. */}
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border py-3 pl-12 pr-3 md:flex-nowrap md:px-5">
        <h1 className="min-w-0 flex-1 basis-full truncate font-medium md:basis-auto">{chat.conversation?.title ?? "…"}</h1>
        <div className="min-w-0 md:ml-auto">
          <ModelPicker
            api={api}
            compact
            label="Modelo de esta conversacion"
            value={ownModel}
            defaultLabel={defaultModel ? `Por defecto (${defaultModel.model})` : "Por defecto"}
            onChange={(choice) => void chat.updateConversation({ provider: choice.provider, model: choice.model })}
            onReset={() => void chat.updateConversation({ provider: null, model: null })}
          />
        </div>
        <select
          aria-label="Modo de permisos"
          className="input w-auto min-w-0 py-1 text-sm"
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
        <div className="chat-column space-y-4 px-5 py-6">
          {chat.state.items.length === 0 && (
            <div className="flex flex-col items-center gap-3 pt-24 text-center">
              <Avatar size={56} />
              <p className="text-2xl text-muted">¿En que te ayudo?</p>
            </div>
          )}
          {chat.state.items.map((item, i) => (
            <MessageView
              key={item.key}
              item={item}
              showIdentity={item.kind === "assistant" && (i === 0 || chat.state.items[i - 1]?.kind === "user")}
              onOpenArtifact={(id) => setArtifact((a) => ({ id, refresh: (a?.refresh ?? 0) + 1 }))} />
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

      <div
        className="border-t border-border p-4"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (e.dataTransfer.files.length) void attach(e.dataTransfer.files);
        }}
      >
        {(pending.length > 0 || uploading > 0) && (
          <div className="chat-column mb-2 flex flex-wrap gap-2" aria-label="Adjuntos pendientes">
            {pending.map((a) => (
              <span key={a.id} className="flex items-center gap-1 rounded-lg border border-border bg-panel px-2 py-1 text-xs">
                {a.view.image ? <img src={a.view.image} alt="" className="size-6 rounded object-cover" /> : <FileText className="size-4" />}
                {a.view.name}
                <button type="button" aria-label={`Quitar ${a.view.name}`} onClick={() => setPending((l) => l.filter((x) => x.id !== a.id))}>
                  <X className="size-3" />
                </button>
              </span>
            ))}
            {uploading > 0 && <Loader2 className="size-4 animate-spin text-muted" aria-label="Subiendo" />}
          </div>
        )}
        <div className="chat-column flex items-end gap-2 rounded-2xl border border-border bg-panel p-2">
          <input
            ref={fileInput}
            type="file"
            multiple
            hidden
            aria-label="Elegir ficheros"
            onChange={(e) => {
              if (e.target.files) void attach(e.target.files);
              e.target.value = "";
            }}
          />
          <button type="button" aria-label="Adjuntar" className="btn-icon" onClick={() => fileInput.current?.click()}>
            <Paperclip className="size-4" />
          </button>
          <textarea
            aria-label="Mensaje"
            className="max-h-60 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-2 outline-none"
            placeholder={`Escribe a ${appearance.assistant_name}…`}
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onPaste={(e) => {
              const files = Array.from(e.clipboardData.files);
              if (files.length) {
                e.preventDefault();
                void attach(files);
              }
            }}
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
            <button type="button" aria-label="Enviar" className="btn-icon-primary" disabled={!draft.trim() || uploading > 0} onClick={submit}>
              <ArrowUp className="size-4" />
            </button>
          )}
        </div>
      </div>
    </div>
    {artifact && (
      <ArtifactPanel api={api} artifactId={artifact.id} refresh={artifact.refresh} onClose={() => setArtifact(null)} />
    )}
    </div>
  );
}
