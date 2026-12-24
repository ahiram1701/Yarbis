import { AlarmClock, Ghost, ArrowDown, ArrowUp, BookOpen, CalendarDays, Code2, FileText, Languages, Lightbulb, ListChecks, Camera, MonitorUp, Loader2, AudioLines, Mic as MicIcon, Paperclip, Pencil, PenLine, Search, Sparkles, Square, X } from "lucide-react";
import { CameraCapture, canUseCamera } from "./CameraCapture";
import { isDesktop } from "../lib/desktop";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { ApiClient } from "../api/client";
import { MODES, chatMode, type AttachmentInfo, type ConversationInfo, type Mode } from "../api/types";
import { dayKey, dayLabel, type UserAttachment } from "../lib/chat-state";
import { ChatSearch } from "./ChatSearch";
import { FollowupBar, FollowupDialog, useFollowups } from "./Followups";
import type { FollowupInfo } from "../api/types";
import { HudStatus } from "./HudStatus";
import { isHolo } from "../lib/appearance";
import { useAppearance } from "../hooks/useAppearance";
import { useChat, type ReturnedMessage } from "../hooks/useChat";
import { ArtifactPanel } from "./ArtifactPanel";
import { ConversationArtifacts } from "./ConversationArtifacts";
import { ChangesCard } from "./ChangesCard";
import { MessageView } from "./MessageView";
import { QueuedMessages } from "./QueuedMessages";
import { loadDraft, saveDraft } from "../lib/drafts";
import { feedback } from "../lib/sounds";
import { fitImage } from "../lib/images";
import { Avatar } from "./Avatar";
import { ModelPicker } from "./ModelPicker";
import { PermissionCard } from "./PermissionCard";
import { RenameInput } from "./ConversationMenu";
import { toast } from "../lib/toast";
import { Mic, primeAudio } from "../lib/voice";
import { VoiceMode } from "./VoiceMode";

export function ChatView({
  api,
  conversationId,
  defaultMode,
  defaultModel,
  onActivity,
  headerMenu,
  initialSearch,
  escapeCancels = true,
  onOpenGallery,
  onFork,
  onDiscard,
}: {
  /** Seguir en otra conversacion desde el final de un turno. */
  onFork?: (until: { turn: number; text: string }) => void;
  /** Chat temporal: borrarlo ya. */
  onDiscard?: () => void;
  /** Ir a la galeria de artefactos de todas las conversaciones. */
  onOpenGallery?: () => void;
  /** Menu «⋯» de la conversacion (lo pone App, que tiene proyectos y acciones). */
  headerMenu?: (conversation: ConversationInfo, actions: { rename: () => void; copyMarkdown: () => void }) => ReactNode;
  /** Abrir con la busqueda dentro de la conversacion ya escrita (desde la barra lateral). */
  initialSearch?: string;
  /** Esc en el cuadro de mensaje cancela la respuesta (en la ventana rapida Esc la oculta). */
  escapeCancels?: boolean;
  api: ApiClient;
  conversationId: string;
  defaultMode: Mode;
  /** Proveedor y modelo por defecto (Ajustes), para "Por defecto (…)". */
  defaultModel: { provider: string; model: string } | null;
  onActivity: () => void;
}) {
  /** Se detuvo antes de leerlo: vuelve al cuadro, delante de lo que ya hubiera escrito. */
  const takeBack = (messages: ReturnedMessage[]) => {
    const text = messages.map((m) => m.text).join("\n\n");
    setDraft((d) => {
      if (!d.trim()) return text;
      return `${text}\n\n${d}`;
    });
    setPending((list) => [...messages.flatMap((m) => m.attachments), ...list]);
  };
  const chat = useChat(api, conversationId, onActivity, takeBack);
  const appearance = useAppearance();
  const [draft, setDraft] = useState(() => loadDraft(conversationId));
  const loaded = chat.conversation !== null;
  const temporary = Boolean((chat.conversation?.settings as { temporary?: boolean } | undefined)?.temporary);
  // De un chat temporal no se guarda ni el borrador.
  useEffect(() => {
    if (loaded && !temporary) saveDraft(conversationId, draft);
  }, [conversationId, draft, loaded, temporary]);
  const [editingTitle, setEditingTitle] = useState(false);
  const [pending, setPending] = useState<{ id: string; view: UserAttachment }[]>([]);
  const [uploads, setUploads] = useState<{ key: number; name: string; progress: number }[]>([]);
  const uploading = uploads.length;
  const uploadSeq = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  // Solo se sigue el final si el usuario ya estaba abajo: si sube a leer, no se le arrastra.
  const [atBottom, setAtBottom] = useState(true);
  const stick = useRef(true);
  const [artifact, setArtifact] = useState<{ id: string; refresh: number } | null>(null);
  const latest = chat.state.artifact;
  const [voiceMode, setVoiceMode] = useState(false);
  const [dictation, setDictation] = useState<"off" | "recording" | "transcribing">("off");
  const dictationMic = useRef<Mic | null>(null);

  /** Dictado: graba hasta volver a pulsar y escribe lo que dijiste en el cuadro. */
  const toggleDictation = async () => {
    if (dictation === "transcribing") return;
    if (dictation === "recording") {
      setDictation("transcribing");
      const got = await dictationMic.current?.stop();
      dictationMic.current = null;
      if (!got) setDictation("off"); // casi nada grabado: no hay nada que transcribir
      return;
    }
    const mic = new Mic(
      {
        onUtterance: (wav) => {
          void api
            .transcribe(wav)
            .then(({ text }) => {
              if (text.trim()) setDraft((d) => (d.trim() ? `${d.trimEnd()} ${text.trim()}` : text.trim()));
            })
            .catch((e: unknown) => toast(`No pude transcribir: ${e instanceof Error ? e.message : String(e)}`))
            .finally(() => setDictation("off"));
        },
      },
      "manual",
    );
    try {
      await mic.start();
      dictationMic.current = mic;
      setDictation("recording");
    } catch (e) {
      toast(`No puedo usar el micrófono: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  useEffect(() => () => void dictationMic.current?.stop(), []);
  const [searching, setSearching] = useState(Boolean(initialSearch));
  const [energy, setEnergy] = useState(0);
  const [flash, setFlash] = useState<string | null>(null);
  const suggestions = useMemo(() => pickSuggestions(), []);
  const followups = useFollowups(api, conversationId);
  // null: cerrado; "new": crear; un seguimiento: editarlo.
  const [followupDialog, setFollowupDialog] = useState<FollowupInfo | "new" | null>(null);

  // Ctrl/⌘+F: buscar dentro de la conversacion.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setSearching(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const searchRoot = useCallback(() => scroller.current, []);
  const jumpTo = (key: string) => {
    stick.current = false;
    document.querySelector(`[data-item="${CSS.escape(key)}"]`)?.scrollIntoView({ block: "center", behavior: "smooth" });
    setFlash(key);
  };
  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(null), 1600);
    return () => clearTimeout(t);
  }, [flash]);

  const copyMarkdown = () => {
    const name = appearance.assistant_name;
    const text = chat.state.items
      .filter((i) => i.kind !== "notice" && i.text)
      .map((i) => `**${i.kind === "user" ? "Tú" : name}:**\n\n${i.kind === "notice" ? "" : i.text}`)
      .join("\n\n---\n\n");
    const doc = `# ${chat.conversation?.title ?? "Conversación"}\n\n${text}\n`;
    void navigator.clipboard?.writeText(doc).then(
      () => toast("Conversación copiada como Markdown."),
      () => toast.error("No se pudo copiar."),
    );
  };
  const lastUser = chat.state.items.findLastIndex((i) => i.kind === "user");
  // Por cada item: los resultados de web_search de su turno (desde el ultimo mensaje tuyo).
  const turnSearches = useMemo(() => {
    const out: (string | undefined)[][] = [];
    let current: (string | undefined)[] = [];
    chat.state.items.forEach((item, i) => {
      if (item.kind === "user") {
        current = [];
      } else if (item.kind === "assistant") {
        current.push(...item.tools.filter((t) => t.name === "web_search").map((t) => t.output));
      }
      out[i] = current;
    });
    return out;
  }, [chat.state.items]);
  // Ultima respuesta de cada turno terminado: desde ahi se puede seguir en otra conversacion.
  const forkPoints = useMemo(() => {
    const out: ({ turn: number; text: string } | undefined)[] = [];
    let turn = 0;
    let text = "";
    let last = -1;
    const close = () => {
      if (last >= 0 && turn) out[last] = { turn, text };
      last = -1;
    };
    chat.state.items.forEach((item, i) => {
      if (item.kind === "user") {
        close();
        turn += 1;
        text = item.text;
      } else if (item.kind === "assistant") last = i;
    });
    if (!chat.busy) close();
    return out;
  }, [chat.state.items, chat.busy]);
  const lastItem = chat.state.items.at(-1);
  // Escribiendo la respuesta: el avatar vivo «habla».
  const speaking = lastItem?.kind === "assistant" && lastItem.streaming && lastItem.text.length > 0;

  useEffect(() => {
    if (latest) setArtifact({ id: latest.id, refresh: latest.version });
  }, [latest]);

  // Miniatura pequena: una foto de 50 MB no se guarda entera como data: URL en el chat.
  const readPreview = (file: File) =>
    file.type.startsWith("image/") ? fitImage(file, 768, 300_000).catch(() => undefined) : Promise.resolve(undefined);

  const attach = async (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      const key = ++uploadSeq.current;
      setUploads((list) => [...list, { key, name: file.name, progress: 0 }]);
      const onProgress = (progress: number) => setUploads((list) => list.map((u) => (u.key === key ? { ...u, progress } : u)));
      try {
        const [info, image]: [AttachmentInfo, string | undefined] = await Promise.all([api.uploadAttachment(file, onProgress, conversationId), readPreview(file)]);
        setPending((list) => [...list, { id: info.id, view: { name: info.name, mediaType: info.media_type, ...(image ? { image } : {}) } }]);
      } catch (e) {
        chat.setError(`${file.name}: ${String(e)}`);
      } finally {
        setUploads((list) => list.filter((u) => u.key !== key));
      }
    }
  };
  const convSettings = (chat.conversation?.settings ?? {}) as { mode?: Mode; provider?: string | null; model?: string | null };
  const mode = chatMode((convSettings.mode ?? defaultMode) as Mode);
  const ownModel =
    convSettings.model ? { provider: convSettings.provider ?? defaultModel?.provider ?? "", model: convSettings.model } : null;

  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ block: "end" });
  }, [chat.state.items, chat.state.permissions, chat.changes, chat.state.queue.length]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    stick.current = near;
    setAtBottom(near);
  };

  const toBottom = () => {
    stick.current = true;
    setAtBottom(true);
    bottom.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  };

  // El cuadro crece con el texto hasta su altura maxima (max-h-60) y luego hace scroll.
  useLayoutEffect(() => {
    const el = textarea.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [draft]);

  useEffect(() => {
    if (window.matchMedia?.("(pointer: fine)").matches) textarea.current?.focus();
  }, [conversationId]);

  const submit = async () => {
    const text = draft.trim();
    // `sending` cubre la captura de pantalla previa: sin el, un segundo envio se perderia.
    if (!text || (chat.busy && !chat.running) || uploading || sending.current) return;
    sending.current = true;
    setDraft("");
    let attachments = pending;
    setPending([]);
    stick.current = true;
    feedback("send");
    setEnergy((n) => n + 1);
    // Compartiendo pantalla: cada mensaje lleva una captura nueva.
    if (sharingScreen) {
      try {
        const info = await api.captureScreen(conversationId);
        attachments = [...attachments, { id: info.id, view: { name: info.name, mediaType: info.media_type } }];
      } catch (e) {
        chat.setError(`No pude capturar la pantalla: ${String(e)}`);
      }
    }
    try {
      await chat.send(text, attachments);
    } finally {
      sending.current = false;
    }
  };
  const sending = useRef(false);

  const [sharingScreen, setSharingScreen] = useState(false);
  const [camera, setCamera] = useState(false);
  const desktop = isDesktop();

  const suggest = (text: string) => {
    setDraft(text);
    requestAnimationFrame(() => {
      const el = textarea.current;
      el?.focus();
      el?.setSelectionRange(text.length, text.length);
    });
  };

  return (
    <div className="flex h-full">
    <div className="flex min-w-0 flex-1 flex-col">
      {/* En movil: el titulo en su propia fila (junto al boton de menu) y los selectores debajo. */}
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border py-2.5 pl-12 pr-3 md:flex-nowrap md:px-5 md:py-3">
        {editingTitle && chat.conversation ? (
          <RenameInput
            initial={chat.conversation.title}
            className="flex-1 basis-full font-medium md:basis-auto"
            onDone={(title) => {
              setEditingTitle(false);
              if (title) void chat.updateConversation({ title }).catch(toast.error);
            }}
          />
        ) : (
          <div className="flex min-w-0 flex-1 basis-full items-center gap-1.5 md:basis-auto">
          <Avatar size={22} live thinking={chat.busy} speaking={speaking} className="mr-1 shrink-0" />
          <h1 className="group/title flex min-w-0 flex-1 items-center gap-1 font-medium">
            <button
              type="button"
              className="block min-w-0 rounded px-1 -mx-1 text-left hover:bg-hover"
              title="Renombrar conversación (F2)"
              disabled={!chat.conversation}
              onClick={() => setEditingTitle(true)}
            >
              <span className="row-title">{chat.conversation?.title || "…"}</span>
            </button>
            <Pencil aria-hidden className="size-3.5 shrink-0 text-muted opacity-0 transition-opacity group-hover/title:opacity-100" />
          </h1>
          <button
            type="button"
            aria-label="Buscar en esta conversación"
            title={`Buscar en esta conversación (${navigator.platform.startsWith("Mac") ? "⌘" : "Ctrl+"}F)`}
            className="btn-icon shrink-0 text-muted pointer-coarse:size-10"
            onClick={() => setSearching((v) => !v)}
          >
            <Search className="size-4" />
          </button>
          <ConversationArtifacts
            api={api}
            conversationId={conversationId}
            latest={latest}
            openId={artifact?.id}
            onOpen={(id) => setArtifact((a) => ({ id, refresh: (a?.refresh ?? 0) + 1 }))}
            onOpenGallery={onOpenGallery}
          />
          {!temporary && <button
            type="button"
            aria-label="Dar seguimiento"
            title="Dar seguimiento: Yarbis vuelve a esta conversación más tarde"
            className="btn-icon shrink-0 text-muted pointer-coarse:size-10"
            onClick={() => setFollowupDialog("new")}
          >
            <AlarmClock className="size-4" />
          </button>}
          {chat.conversation && !temporary && headerMenu?.(chat.conversation, { rename: () => setEditingTitle(true), copyMarkdown })}
          </div>
        )}
        <div className="-ml-9 flex w-[calc(100%+2.25rem)] min-w-0 items-center gap-2 md:ml-auto md:w-auto">
        {/* En PC estrecha (1024 px) el selector de modelo se encoge (texto cortado) para que
            el de permisos no se salga de la ventana. */}
        <div className="min-w-0 flex-1 md:max-w-56 md:flex-initial">
          <ModelPicker
            api={api}
            compact
            label="Modelo de esta conversación"
            value={ownModel}
            defaultLabel={defaultModel ? `Por defecto (${defaultModel.model})` : "Por defecto"}
            onChange={(choice) => void chat.updateConversation({ provider: choice.provider, model: choice.model })}
            onReset={() => void chat.updateConversation({ provider: null, model: null })}
          />
        </div>
        <select
          aria-label="Modo de permisos"
          className={`input w-auto min-w-0 shrink-0 py-1 text-sm ${mode === "full" ? "border-warn text-warn" : ""}`}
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
        </div>
      </header>
      {isHolo(appearance) && (
        <HudStatus api={api} model={ownModel ?? defaultModel} usage={chat.state.usage} busy={chat.busy} />
      )}
      {temporary && (
        <div role="note" className="flex items-center gap-2 border-b border-border bg-panel px-4 py-1.5 text-xs text-muted md:px-5" data-testid="temporary-notice">
          <Ghost className="size-4 shrink-0" aria-hidden />
          <span className="min-w-0 flex-1">Chat temporal: no usa la memoria ni aparece en la lista, y se borra al salir de él.</span>
          {onDiscard && (
            <button type="button" className="btn shrink-0 px-2 py-1 text-xs" onClick={onDiscard}>
              Borrar ya
            </button>
          )}
        </div>
      )}
      <FollowupBar api={api} items={followups.items} onEdit={setFollowupDialog} onChanged={followups.reload} />
      {followupDialog && (
        <FollowupDialog
          api={api}
          conversationId={conversationId}
          editing={followupDialog === "new" ? null : followupDialog}
          onClose={() => setFollowupDialog(null)}
          onSaved={followups.reload}
        />
      )}
      {searching && (
        <ChatSearch
          items={chat.state.items}
          initial={initialSearch}
          root={searchRoot}
          onJump={jumpTo}
          onClose={() => setSearching(false)}
        />
      )}

      <div className="relative min-h-0 flex-1">
      <div className="chat-backdrop" aria-hidden />
      <div ref={scroller} onScroll={onScroll} className="chat-surface relative h-full overflow-y-auto">
        <div className="chat-column space-y-4 px-4 py-6 md:px-5">
          {chat.state.items.length === 0 && (
            <div className="flex flex-col items-center gap-3 pt-16 text-center md:pt-24">
              <Avatar size={56} live thinking={chat.busy} speaking={speaking} />
              <p className="text-2xl text-muted">
                {greeting()}. <span className="text-fg">¿En qué te ayudo?</span>
              </p>
              <div className="mt-4 grid w-full max-w-lg grid-cols-1 gap-2 sm:grid-cols-2" aria-label="Sugerencias">
                {suggestions.map(({ icon: Icon, label, prompt }) => (
                  <button
                    key={label}
                    type="button"
                    className="flex items-center gap-2 rounded-xl border border-border bg-panel px-3 py-2.5 text-left text-sm hover:border-accent/60 hover:bg-hover"
                    onClick={() => suggest(prompt)}
                  >
                    <Icon className="size-4 shrink-0 text-accent" />
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )}
          {chat.state.items.map((item, i, items) => {
            const at = item.kind !== "notice" ? item.at : undefined;
            const searchOutputs = item.kind === "assistant" ? turnSearches[i] : undefined;
            const prev = items.slice(0, i).findLast((p) => p.kind !== "notice" && p.at);
            const prevAt = prev && prev.kind !== "notice" ? prev.at : undefined;
            const newDay = Boolean(at && (!prevAt || dayKey(prevAt) !== dayKey(at)));
            return (
            <Fragment key={item.key}>
            {newDay && at && (
              <div className="flex items-center gap-3 py-1 text-xs text-muted" role="separator" aria-label={dayLabel(at)}>
                <span className="h-px flex-1 bg-border" />
                {dayLabel(at)}
                <span className="h-px flex-1 bg-border" />
              </div>
            )}
            <div data-item={item.key} data-kind={item.kind} className={`rounded-xl transition-shadow ${flash === item.key ? "search-flash" : ""}`}>
            <MessageView
              item={item}
              api={api}
              searchOutputs={searchOutputs}
              onEdit={
                i === lastUser && !chat.busy && chat.state.permissions.length === 0
                  ? (text) => {
                      stick.current = true;
                      void chat.edit(text);
                    }
                  : undefined
              }
              onRegenerate={
                i === items.length - 1 && item.kind !== "user" && !chat.busy && chat.state.permissions.length === 0
                  ? () => {
                      stick.current = true;
                      void chat.regenerate();
                    }
                  : undefined
              }
              onFork={onFork && !temporary && forkPoints[i] ? () => onFork(forkPoints[i]!) : undefined}
              showIdentity={item.kind === "assistant" && (i === 0 || chat.state.items[i - 1]?.kind === "user")}
              onOpenArtifact={(id) => setArtifact((a) => ({ id, refresh: (a?.refresh ?? 0) + 1 }))} />
            </div>
            </Fragment>
            );
          })}
          {chat.state.permissions.map((request) => (
            <PermissionCard
              key={request.request_id}
              request={request}
              onDecide={(allowed, remember) => chat.decide(request.request_id, allowed, remember)}
            />
          ))}
          {chat.changes && !chat.running && (
            <ChangesCard files={chat.changes.files} onRevert={() => void chat.revert()} />
          )}
          {chat.error && (
            <div role="alert" className="flex items-start gap-2 rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">
              <span className="min-w-0 flex-1 break-words">{chat.error}</span>
              <button type="button" aria-label="Cerrar error" className="shrink-0 hover:opacity-70" onClick={() => chat.setError(null)}>
                <X className="size-4" />
              </button>
            </div>
          )}
          <div ref={bottom} />
        </div>
      </div>
      {!atBottom && (
        <button
          type="button"
          aria-label="Ir al final"
          className="absolute bottom-3 left-1/2 grid size-9 -translate-x-1/2 place-items-center rounded-full border border-border bg-panel text-muted shadow-md hover:text-fg"
          onClick={toBottom}
        >
          <ArrowDown className="size-4" />
        </button>
      )}
      </div>

      <div
        className="composer-bar border-t border-border p-3 pb-[calc(env(safe-area-inset-bottom,0px)+0.75rem)] md:p-4"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (e.dataTransfer.files.length) void attach(e.dataTransfer.files);
        }}
      >
        <QueuedMessages
          items={chat.state.queue}
          waitingPermission={chat.state.permissions.length > 0}
          onRemove={(id) => void chat.unqueue(id)}
          onSendNow={() => void chat.sendNow()}
        />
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
            {uploads.map((u) => (
              <span key={u.key} className="flex items-center gap-1 rounded-lg border border-border bg-panel px-2 py-1 text-xs text-muted" aria-label={`Subiendo ${u.name}`}>
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                {u.name}
                <span className="tabular-nums">{Math.round(u.progress * 100)}%</span>
              </span>
            ))}
          </div>
        )}
        {/* Movil: el texto ocupa su propia fila arriba y los botones van debajo (si no, con tantos botones el cuadro queda de una letra). */}
        <div className="holo-corners chat-column flex flex-wrap items-end gap-2 rounded-2xl border border-border bg-panel p-2 md:flex-nowrap">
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
          <button type="button" aria-label="Adjuntar" title="Adjuntar ficheros" className="btn-icon pointer-coarse:size-10" onClick={() => fileInput.current?.click()}>
            <Paperclip className="size-4" />
          </button>
          {canUseCamera() && (
            <button type="button" aria-label="Foto con la cámara" title="Hacer una foto con la cámara" className="btn-icon pointer-coarse:size-10" onClick={() => setCamera(true)}>
              <Camera className="size-4" />
            </button>
          )}
          {desktop && (
            <button
              type="button"
              aria-label="Compartir pantalla"
              aria-pressed={sharingScreen}
              title={sharingScreen ? "Dejar de compartir la pantalla" : "Compartir pantalla: cada mensaje lleva una captura"}
              className={`btn-icon pointer-coarse:size-10 ${sharingScreen ? "text-accent" : ""}`}
              onClick={() => setSharingScreen((v) => !v)}
            >
              <MonitorUp className="size-4" />
            </button>
          )}
          {camera && (
            <CameraCapture
              onClose={() => setCamera(false)}
              onPhoto={(file) => {
                setCamera(false);
                void attach([file]);
              }}
            />
          )}
          <textarea
            ref={textarea}
            // Movil: al abrir el teclado, seguir viendo el ultimo mensaje si ya estabas abajo.
            onFocus={() => stick.current && setTimeout(() => bottom.current?.scrollIntoView({ block: "end" }), 300)}
            aria-label="Mensaje"
            className="max-h-[40dvh] min-h-[2.5rem] min-w-0 flex-1 resize-none bg-transparent px-2 py-2 outline-none max-md:order-first max-md:basis-full"
            enterKeyHint={touch ? "enter" : "send"}
            placeholder={chat.running ? "Añade algo mientras trabaja…" : `Escribe a ${appearance.assistant_name}…`}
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
              if (e.key === "Escape" && chat.running && escapeCancels) {
                e.preventDefault();
                void chat.cancel();
              } else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !touch) {
                // En el movil Intro es salto de linea; se envia con el boton.
                e.preventDefault();
                void submit();
              }
            }}
          />
          {/* En el movil el teclado ya trae dictado: el micro solo en el ordenador. */}
          {!touch && (
            <button
              type="button"
              aria-label={dictation === "recording" ? "Terminar dictado" : "Dictar"}
              title={dictation === "recording" ? "Terminar y escribir lo dicho" : "Dictar con la voz"}
              aria-pressed={dictation === "recording"}
              className={`btn-icon shrink-0 pointer-coarse:size-10 ${dictation === "recording" ? "animate-pulse text-danger" : ""}`}
              disabled={dictation === "transcribing"}
              onClick={() => void toggleDictation()}
            >
              {dictation === "transcribing" ? <Loader2 className="size-4 animate-spin" /> : <MicIcon className="size-4" />}
            </button>
          )}
          {!draft.trim() && !chat.running && (
            <button
              type="button"
              aria-label="Modo voz"
              title="Hablar con la voz (manos libres)"
              className="btn-icon shrink-0 pointer-coarse:size-10"
              onClick={() => {
                primeAudio(); // en este toque: si no, el iPhone no deja sonar la respuesta
                setVoiceMode(true);
              }}
            >
              <AudioLines className="size-4" />
            </button>
          )}
          {chat.running && (
            <button type="button" aria-label="Detener" title="Detener (Esc)" className="btn-icon shrink-0 pointer-coarse:size-10 border border-border max-md:ml-auto" onClick={() => void chat.cancel()}>
              <Square className="size-3.5 fill-current" />
            </button>
          )}
          <div className={`relative shrink-0 rounded-full ${chat.running ? "" : "max-md:ml-auto"}`}>
          {energy > 0 && <span key={energy} className="energy-ring" aria-hidden />}
            <button
              type="button"
              aria-label="Enviar"
              title={chat.running ? "Enviar (Intro): lo lee en cuanto acabe este paso" : "Enviar (Intro)"}
              className="btn-icon-primary send-btn pointer-coarse:size-10"
              disabled={!draft.trim() || uploading > 0 || (chat.busy && !chat.running)}
              onClick={() => void submit()}
            >
              <ArrowUp className="size-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
    {voiceMode && <VoiceMode api={api} chat={chat} assistantName={appearance.assistant_name} onClose={() => setVoiceMode(false)} />}
    {artifact && (
      <ArtifactPanel api={api} artifactId={artifact.id} refresh={artifact.refresh} onClose={() => setArtifact(null)} />
    )}
    </div>
  );
}

/** Pantalla tactil sin raton (movil o tableta). */
const touch = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse) and (hover: none)").matches === true;

const SUGGESTIONS = [
  { icon: Lightbulb, label: "Explícame un concepto", prompt: "Explícame de forma sencilla qué es " },
  { icon: Code2, label: "Ayúdame con código", prompt: "Revisa este código y dime cómo mejorarlo:\n\n" },
  { icon: PenLine, label: "Redacta un texto", prompt: "Redacta un correo breve y cordial para " },
  { icon: ListChecks, label: "Planifica una tarea", prompt: "Hazme un plan paso a paso para " },
  { icon: Languages, label: "Traduce algo", prompt: "Traduce al inglés, con tono natural:\n\n" },
  { icon: BookOpen, label: "Resume un texto", prompt: "Resume en 5 puntos clave:\n\n" },
  { icon: CalendarDays, label: "Organiza mi semana", prompt: "Ayúdame a organizar mi semana. Estas son mis tareas: " },
  { icon: Sparkles, label: "Dame ideas", prompt: "Dame 10 ideas creativas para " },
];

/** Cuatro sugerencias al azar (cambian cada vez que abres una conversacion vacia). */
function pickSuggestions() {
  return [...SUGGESTIONS].sort(() => Math.random() - 0.5).slice(0, 4);
}

/** Saludo segun la hora del dia. */
export function greeting(now = new Date()): string {
  const h = now.getHours();
  if (h < 6) return "Buenas noches";
  if (h < 12) return "Buenos días";
  if (h < 20) return "Buenas tardes";
  return "Buenas noches";
}
