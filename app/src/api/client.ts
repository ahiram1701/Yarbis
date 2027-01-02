import type { EngineConnection } from "./connection";
import { parseSse } from "./sse";
import {
  type AppIconStatus,
  TERMINAL_EVENTS,
  type ConversationCreate,
  type ConversationDetail,
  type ConversationInfo,
  type ConversationPatch,
  type EngineEvent,
  type ModelInfo,
  type ProviderModels,
  type SearchHit,
  type FileChange,
  type AutomationEventInfo,
  type AutomationInfo,
  type AutomationSecret,
  type AutomationSpec,
  type AutomationsStatus,
  type FollowupCreate,
  type FollowupInfo,
  type FollowupPatch,
  type Health,
  type UpdateReport,
  type UpdateStatus,
  type ArtifactDetail,
  type VoiceStatus,
  type WakeResult,
  type NotificationInfo,
  type ScheduledTaskStatus,
  type TelegramStatus,
  type RemoteStatus,
  type ImportReport,
  type ArtifactInfo,
  type ArtifactPatch,
  type ArtifactShare,
  type AttachmentInfo,
  type CatalogEntry,
  type ForgedVersion,
  type McpServerStatus,
  type PluginInfo,
  type ProjectInfo,
  type SkillInfo,
  type MemoryEntry,
  type RunEvent,
  type Settings,
  type SettingsView,
  type ToolInfo,
} from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export class ApiClient {
  constructor(
    private readonly conn: EngineConnection,
    private readonly fetchImpl: typeof fetch = (...args) => fetch(...args),
  ) {}

  private readonly listeners = new Set<(event: EngineEvent) => void>();
  private eventsAbort: AbortController | null = null;
  private readonly connectionListeners = new Set<(connected: boolean) => void>();
  /** Estado del canal de eventos: null hasta el primer intento. */
  connected: boolean | null = null;

  /** Avisa cuando el canal de eventos con el motor se cae o vuelve. */
  onConnection(listener: (connected: boolean) => void): () => void {
    this.connectionListeners.add(listener);
    return () => this.connectionListeners.delete(listener);
  }

  private setConnected(connected: boolean) {
    if (this.connected === connected) return;
    this.connected = connected;
    for (const listener of [...this.connectionListeners]) listener(connected);
  }

  /**
   * Avisos en vivo del motor (lo que haga el movil u otra ventana). Una sola conexion
   * compartida; se reconecta sola y, tras un corte, emite `resync` para recargar.
   */
  onEngineEvent(listener: (event: EngineEvent) => void): () => void {
    this.listeners.add(listener);
    if (!this.eventsAbort) void this.streamEvents();
    return () => {
      this.listeners.delete(listener);
      if (!this.listeners.size) {
        this.eventsAbort?.abort();
        this.eventsAbort = null;
      }
    };
  }

  private emit(event: EngineEvent) {
    for (const listener of [...this.listeners]) {
      try {
        listener(event);
      } catch (error) {
        console.error("oyente de eventos", error);
      }
    }
  }

  private async streamEvents() {
    const controller = new AbortController();
    this.eventsAbort = controller;
    const { signal } = controller;
    let attempt = 0;
    let connectedBefore = false;
    while (!signal.aborted) {
      try {
        const response = await this.fetchImpl(`${this.conn.baseUrl}/api/events`, {
          headers: { Authorization: `Bearer ${this.conn.token}` },
          signal,
        });
        if (!response.ok || !response.body) throw new ApiError(response.status, "Sin canal de eventos");
        for await (const message of parseSse(response.body)) {
          if (message.event === "ready") {
            this.setConnected(true);
            if (connectedBefore) this.emit({ type: "resync" });
            connectedBefore = true;
            attempt = 0;
            continue;
          }
          this.emit(JSON.parse(message.data) as EngineEvent);
        }
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) this.emit({ type: "unauthorized" });
      }
      this.setConnected(false);
      await new Promise((resolve) => setTimeout(resolve, Math.min(500 * 2 ** attempt, 10_000)));
      attempt++;
    }
  }

  private async request<T>(method: string, path: string, body?: unknown, init: { keepalive?: boolean } = {}): Promise<T> {
    const response = await this.fetchRaw(method, path, body, init);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  /** Como `request`, pero devuelve el cuerpo como Blob (audio, ficheros exportados). */
  private async blob(method: string, path: string, body?: unknown): Promise<Blob> {
    return (await this.fetchRaw(method, path, body)).blob();
  }

  private async fetchRaw(method: string, path: string, body?: unknown, init: { keepalive?: boolean } = {}): Promise<Response> {
    const isForm = typeof FormData !== "undefined" && body instanceof FormData;
    const response = await this.fetchImpl(`${this.conn.baseUrl}${path}`, {
      method,
      ...init,
      headers: {
        Authorization: `Bearer ${this.conn.token}`,
        ...(body === undefined || isForm ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    });
    if (!response.ok) {
      let detail = response.statusText;
      try {
        const payload = (await response.json()) as { detail?: unknown };
        detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      } catch {
        /* cuerpo no JSON */
      }
      if (response.status === 401) this.emit({ type: "unauthorized" });
      throw new ApiError(response.status, detail);
    }
    return response;
  }

  health = () => this.request<Health>("GET", "/api/health");
  /** Version actual y la nueva que encontro la app de escritorio. */
  appUpdate = () => this.request<UpdateStatus>("GET", "/api/app/update");
  /** El escritorio informa lo que encontro y en que paso va. */
  reportAppUpdate = (report: UpdateReport) => this.request<UpdateStatus>("POST", "/api/app/update/status", report);
  /** Pide a la app de escritorio que instale la version nueva. */
  installAppUpdate = () => this.request<UpdateStatus>("POST", "/api/app/update/install");
  checkAppUpdate = () => this.request<UpdateStatus>("POST", "/api/app/update/check");
  listConversations = (projectId?: string, includeArchived = false) => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (includeArchived) params.set("include_archived", "true");
    const query = params.toString();
    return this.request<ConversationInfo[]>("GET", `/api/conversations${query ? `?${query}` : ""}`);
  };
  createConversation = (body: ConversationCreate = {}) =>
    this.request<ConversationInfo>("POST", "/api/conversations", body);
  getConversation = (id: string) => this.request<ConversationDetail>("GET", `/api/conversations/${id}`);
  renameConversation = (id: string, title: string) => this.patchConversation(id, { title });
  patchConversation = (id: string, body: ConversationPatch) =>
    this.request<ConversationInfo>("PATCH", `/api/conversations/${id}`, body);
  editMessage = (id: string, text: string) =>
    this.request<{ run_id: string }>("POST", `/api/conversations/${id}/edit`, { text });
  search = (q: string) => this.request<SearchHit[]>("GET", `/api/search?q=${encodeURIComponent(q)}`);
  /** `leaving`: la pagina se cierra (chat temporal); la peticion tiene que sobrevivirla. */
  deleteConversation = (id: string, leaving = false) =>
    this.request<void>("DELETE", `/api/conversations/${id}`, undefined, leaving ? { keepalive: true } : {});
  /** Copia la conversacion (entera, o hasta el final del turno que empieza en tu mensaje n.º `turn`). */
  forkConversation = (id: string, until: { turn: number; text: string } | null = null) =>
    this.request<ConversationInfo>("POST", `/api/conversations/${id}/fork`, until ?? {});
  sendMessage = (id: string, text: string, attachmentIds: string[] = [], opts: { voice?: boolean; research?: boolean } = {}) =>
    this.request<{ run_id: string; queued_id?: string | null }>("POST", `/api/conversations/${id}/messages`, {
      text,
      attachment_ids: attachmentIds,
      ...(opts.voice ? { voice: true } : {}),
      ...(opts.research ? { research: true } : {}),
    });
  voiceStatus = () => this.request<VoiceStatus>("GET", "/api/voice/status");
  voicePrepare = () => this.request<VoiceStatus>("POST", "/api/voice/prepare");
  /**
   * `prompt`: lo ultimo que dijo el asistente (contexto para entender la respuesta).
   * `checkSpeaker` (modo voz): si esta activo «Solo hacerme caso a mi» y habla otra
   * persona, no se transcribe y vuelve `other_voice`.
   */
  transcribe = async (audio: Blob, name = "voz.wav", prompt = "", checkSpeaker = false) => {
    const form = new FormData();
    form.append("file", audio, name);
    if (prompt) form.append("prompt", prompt.slice(-500));
    if (checkSpeaker) form.append("check_speaker", "true");
    return this.request<{ text: string; other_voice?: boolean }>("POST", "/api/voice/transcribe", form);
  };
  /** Una frase tuya mas para reconocer tu voz. */
  voiceEnroll = async (audio: Blob) => {
    const form = new FormData();
    form.append("file", audio, "voz.wav");
    return this.request<VoiceStatus>("POST", "/api/voice/enroll", form);
  };
  voiceForget = () => this.request<VoiceStatus>("DELETE", "/api/voice/enroll");
  speak = (text: string) => this.blob("POST", "/api/voice/speak", { text });
  /** ¿La frase empieza por el nombre del asistente? 409 si la voz no es local. */
  wake = async (audio: Blob) => {
    const form = new FormData();
    form.append("file", audio, "voz.wav");
    return this.request<WakeResult>("POST", "/api/voice/wake", form);
  };
  attachmentBlob = (id: string) => this.blob("GET", `/api/attachments/${id}/content`);
  regenerate = (id: string) => this.request<{ run_id: string }>("POST", `/api/conversations/${id}/regenerate`);
  cancelRun = (runId: string) => this.request<void>("POST", `/api/runs/${runId}/cancel`);
  /** Quita un mensaje que aun espera a que Yarbis lo lea. */
  unqueueMessage = (runId: string, queuedId: string) => this.request<void>("DELETE", `/api/runs/${runId}/queue/${queuedId}`);
  /** Detiene lo que hace y atiende ya los mensajes en espera. */
  sendQueueNow = (runId: string) => this.request<{ run_id: string }>("POST", `/api/runs/${runId}/queue/now`);
  decidePermission = (runId: string, requestId: string, allowed: boolean, remember = false) =>
    this.request<void>("POST", `/api/runs/${runId}/permissions/${requestId}`, { allowed, remember });
  getSettings = () => this.request<SettingsView>("GET", "/api/settings");
  putSettings = (settings: Settings) => this.request<SettingsView>("PUT", "/api/settings", settings);
  putSecret = (name: string, value: string) => this.request<void>("PUT", `/api/secrets/${name}`, { value });
  deleteSecret = (name: string) => this.request<void>("DELETE", `/api/secrets/${name}`);
  listModels = (providerId: string) =>
    this.request<ModelInfo[]>("GET", `/api/providers/${providerId}/models`);
  listAllModels = (refresh = false) => this.request<ProviderModels[]>("GET", `/api/models${refresh ? "?refresh=true" : ""}`);
  listTools = () => this.request<ToolInfo[]>("GET", "/api/tools");
  getChanges = (runId: string) => this.request<FileChange[]>("GET", `/api/runs/${runId}/changes`);
  revertRun = (runId: string) => this.request<string[]>("POST", `/api/runs/${runId}/revert`);
  listMemories = (q = "") => this.request<MemoryEntry[]>("GET", `/api/memories?q=${encodeURIComponent(q)}`);
  addMemory = (content: string, tags: string[] = []) =>
    this.request<MemoryEntry>("POST", "/api/memories", { content, tags });
  deleteMemory = (id: number) => this.request<void>("DELETE", `/api/memories/${id}`);
  mcpStatus = () => this.request<McpServerStatus[]>("GET", "/api/mcp");
  mcpCatalog = () => this.request<CatalogEntry[]>("GET", "/api/mcp/catalog");
  mcpReconnect = (name: string) => this.request<void>("POST", `/api/mcp/${name}/reconnect`);
  mcpLogout = (name: string) => this.request<void>("POST", `/api/mcp/${name}/logout`);
  listSkills = () => this.request<SkillInfo[]>("GET", "/api/skills");
  listPlugins = () => this.request<PluginInfo[]>("GET", "/api/plugins");
  installPlugin = (source: string, replace = false) => this.request<PluginInfo[]>("POST", "/api/plugins", { source, replace });
  removePlugin = (name: string) => this.request<void>("DELETE", `/api/plugins/${name}`);
  /** Sube un fichero (hasta 2 GB). Con `onProgress` va por XHR para saber cuanto lleva (0..1). */
  /** Checkpoints instalados en ComfyUI (con la URL indicada o la de Ajustes). */
  comfyCheckpoints = (url?: string) =>
    this.request<string[]>("GET", `/api/images/comfyui/checkpoints${url ? `?url=${encodeURIComponent(url)}` : ""}`);

  /** "Compartir pantalla": captura del equipo del motor, ya guardada como adjunto. */
  captureScreen(conversationId?: string): Promise<AttachmentInfo> {
    return this.request<AttachmentInfo>("POST", `/api/screen/capture${conversationId ? `?conversation_id=${conversationId}` : ""}`);
  }

  /** `conversationId`: donde se sube (si es un chat temporal, se borra con el aunque no se envie). */
  async uploadAttachment(file: File, onProgress?: (fraction: number) => void, conversationId?: string): Promise<AttachmentInfo> {
    const form = new FormData();
    form.append("file", file, file.name);
    const url = `${this.conn.baseUrl}/api/attachments${conversationId ? `?conversation_id=${conversationId}` : ""}`;
    if (onProgress && typeof XMLHttpRequest !== "undefined") {
      return new Promise<AttachmentInfo>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", url);
        xhr.setRequestHeader("Authorization", `Bearer ${this.conn.token}`);
        xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
        xhr.onerror = () => reject(new ApiError(0, "No se pudo subir el fichero"));
        xhr.onload = () => {
          let payload: unknown = null;
          try {
            payload = JSON.parse(xhr.responseText);
          } catch {
            /* respuesta sin JSON */
          }
          if (xhr.status >= 200 && xhr.status < 300) return resolve(payload as AttachmentInfo);
          const detail = (payload as { detail?: unknown } | null)?.detail;
          reject(new ApiError(xhr.status, typeof detail === "string" ? detail : xhr.statusText));
        };
        xhr.send(form);
      });
    }
    const response = await this.fetchImpl(url, {
      method: "POST",
      headers: { Authorization: `Bearer ${this.conn.token}` },
      body: form,
    });
    if (!response.ok) {
      const payload = (await response.json().catch(() => ({}))) as { detail?: unknown };
      throw new ApiError(response.status, typeof payload.detail === "string" ? payload.detail : response.statusText);
    }
    return (await response.json()) as AttachmentInfo;
  }
  listNotifications = () => this.request<NotificationInfo[]>("GET", "/api/notifications");
  readNotifications = (ids?: number[]) => this.request<void>("POST", "/api/notifications/read", { ids: ids ?? null });
  clearNotifications = () => this.request<void>("DELETE", "/api/notifications");
  /** Latido de esta ventana: que conversacion mira el usuario (para no avisarle de lo que ya ve). */
  /** Al irte (visible=false) va con keepalive: llega aunque el sistema congele la app justo despues. */
  presence = (clientId: string, conversationId: string | null, visible: boolean) =>
    this.request<void>(
      "POST",
      "/api/presence",
      { client_id: clientId, conversation_id: conversationId, visible },
      visible ? {} : { keepalive: true },
    );
  proactiveStatus = () => this.request<ScheduledTaskStatus[]>("GET", "/api/proactive");
  runTask = (id: string) => this.request<{ run_id: string }>("POST", `/api/proactive/${id}/run`);
  listAutomations = () => this.request<AutomationInfo[]>("GET", "/api/automations");
  automationsStatus = () => this.request<AutomationsStatus>("GET", "/api/automations/status");
  createAutomation = (spec: AutomationSpec) => this.request<AutomationInfo>("POST", "/api/automations", spec);
  replaceAutomation = (id: string, spec: AutomationSpec) => this.request<AutomationInfo>("PUT", `/api/automations/${id}`, spec);
  deleteAutomation = (id: string) => this.request<void>("DELETE", `/api/automations/${id}`);
  activateAutomation = (id: string, version: number) => this.request<AutomationInfo>("POST", `/api/automations/${id}/activate`, { version });
  pauseAutomation = (id: string) => this.request<AutomationInfo>("POST", `/api/automations/${id}/pause`);
  testAutomation = (id: string) => this.request<void>("POST", `/api/automations/${id}/test`);
  automationSecret = (id: string) => this.request<AutomationSecret>("POST", `/api/automations/${id}/secret`);
  automationEvents = (id: string) => this.request<AutomationEventInfo[]>("GET", `/api/automations/${id}/events`);
  telegramStatus = () => this.request<TelegramStatus>("GET", "/api/telegram");
  telegramPairing = () => this.request<{ code: string; expires_in: number }>("POST", "/api/telegram/pairing");
  telegramUnpair = () => this.request<void>("DELETE", "/api/telegram/pairing");
  importLegacy = (path: string, force = false) => this.request<ImportReport>("POST", "/api/import-legacy", { path, force });
  remoteStatus = () => this.request<RemoteStatus>("GET", "/api/remote");
  remoteNewToken = () => this.request<RemoteStatus>("POST", "/api/remote/token");
  remoteRevoke = () => this.request<void>("DELETE", "/api/remote/token");
  appIconStatus = () => this.request<AppIconStatus>("GET", "/api/appearance/icon");
  removeAppIcon = () => this.request<AppIconStatus>("DELETE", "/api/appearance/icon");
  async putAppIcon(png: Blob): Promise<AppIconStatus> {
    const form = new FormData();
    form.append("file", png, "app-icon.png");
    const response = await this.fetchImpl(`${this.conn.baseUrl}/api/appearance/icon`, {
      method: "PUT",
      headers: { Authorization: `Bearer ${this.conn.token}` },
      body: form,
    });
    if (!response.ok) {
      const payload = (await response.json().catch(() => ({}))) as { detail?: unknown };
      throw new ApiError(response.status, typeof payload.detail === "string" ? payload.detail : response.statusText);
    }
    return (await response.json()) as AppIconStatus;
  }
  /** URL publica del icono propio (la usan el manifest, el favicon y la app de escritorio). */
  appIconUrl = (size: 192 | 512, version: number) => `${this.conn.baseUrl}/app-icon-${size}.png?v=${version}`;
  serviceStatus = () => this.request<{ installed: boolean }>("GET", "/api/service");
  removeService = () => this.request<{ installed: boolean }>("DELETE", "/api/service");
  listFollowups = (conversationId?: string) =>
    this.request<FollowupInfo[]>(
      "GET",
      `/api/followups${conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ""}`,
    );
  createFollowup = (conversationId: string, body: FollowupCreate) =>
    this.request<FollowupInfo>("POST", `/api/conversations/${conversationId}/followups`, body);
  patchFollowup = (id: number, body: FollowupPatch) => this.request<FollowupInfo>("PATCH", `/api/followups/${id}`, body);
  cancelFollowup = (id: number) => this.request<void>("DELETE", `/api/followups/${id}`);
  runFollowup = (id: number) => this.request<{ run_id: string }>("POST", `/api/followups/${id}/run`);
  pushInfo = () => this.request<{ public_key: string }>("GET", "/api/push");
  pushSubscribe = (subscription: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    this.request<void>("POST", "/api/push/subscriptions", subscription);
  pushUnsubscribe = (endpoint: string) => this.request<void>("POST", "/api/push/unsubscribe", { endpoint });
  pushTest = (endpoint: string) => this.request<void>("POST", "/api/push/test", { endpoint });
  remotePairingCode = () => this.request<{ code: string; expires_in: number }>("POST", "/api/remote/pairing");
  remoteRetry = () => this.request<RemoteStatus>("POST", "/api/remote/retry");
  listArtifacts = (conversationId: string) =>
    this.request<ArtifactInfo[]>("GET", `/api/conversations/${conversationId}/artifacts`);
  getArtifact = (id: string, version?: number) =>
    this.request<ArtifactDetail>("GET", `/api/artifacts/${id}${version ? `?version=${version}` : ""}`);
  listAllArtifacts = (query = "") => this.request<ArtifactInfo[]>("GET", `/api/artifacts${query ? `?q=${encodeURIComponent(query)}` : ""}`);
  patchArtifact = (id: string, body: ArtifactPatch) => this.request<ArtifactDetail>("PATCH", `/api/artifacts/${id}`, body);
  deleteArtifact = (id: string) => this.request<void>("DELETE", `/api/artifacts/${id}`);
  artifactShare = (id: string) => this.request<ArtifactShare>("GET", `/api/artifacts/${id}/share`);
  shareArtifact = (id: string) => this.request<ArtifactShare>("POST", `/api/artifacts/${id}/share`);
  unshareArtifact = (id: string) => this.request<void>("DELETE", `/api/artifacts/${id}/share`);
  artifactDataKeys = (id: string) => this.request<string[]>("GET", `/api/artifacts/${id}/data`);
  getArtifactData = async (id: string, key: string) =>
    (await this.request<{ value: unknown }>("GET", `/api/artifacts/${id}/data/${encodeURIComponent(key)}`)).value;
  putArtifactData = (id: string, key: string, value: unknown) =>
    this.request<void>("PUT", `/api/artifacts/${id}/data/${encodeURIComponent(key)}`, { value });
  deleteArtifactData = (id: string, key: string) => this.request<void>("DELETE", `/api/artifacts/${id}/data/${encodeURIComponent(key)}`);
  askFromArtifact = async (id: string, prompt: string, system?: string) =>
    (await this.request<{ text: string }>("POST", `/api/artifacts/${id}/ask`, { prompt, system: system ?? null })).text;
  /** Fichero de Office del artefacto (DOCX o XLSX) como Blob. */
  async exportArtifact(id: string, format: "docx" | "xlsx"): Promise<Blob> {
    const response = await this.fetchImpl(`${this.conn.baseUrl}/api/artifacts/${id}/export?format=${format}`, {
      headers: { Authorization: `Bearer ${this.conn.token}` },
    });
    if (!response.ok) {
      const payload = (await response.json().catch(() => ({}))) as { detail?: unknown };
      throw new ApiError(response.status, typeof payload.detail === "string" ? payload.detail : response.statusText);
    }
    return response.blob();
  }
  listProjects = () => this.request<ProjectInfo[]>("GET", "/api/projects");
  createProject = (name: string) => this.request<ProjectInfo>("POST", "/api/projects", { name });
  getProject = (id: string) => this.request<ProjectInfo>("GET", `/api/projects/${id}`);
  patchProject = (id: string, body: { name?: string; instructions?: string; workspace?: string; color?: string; emoji?: string }) =>
    this.request<ProjectInfo>("PATCH", `/api/projects/${id}`, body);
  deleteProject = (id: string) => this.request<void>("DELETE", `/api/projects/${id}`);
  addProjectFile = (id: string, attachmentId: string) =>
    this.request<ProjectInfo>("POST", `/api/projects/${id}/files`, { attachment_id: attachmentId });
  removeProjectFile = (id: string, attachmentId: string) =>
    this.request<ProjectInfo>("DELETE", `/api/projects/${id}/files/${attachmentId}`);
  listForged = () => this.request<ForgedVersion[]>("GET", "/api/forge");
  forgeSandbox = () => this.request<{ backend: string; os_isolation: boolean }>("GET", "/api/forge/sandbox");
  setForgedStatus = (name: string, version: number, action: "approve" | "revoke") =>
    this.request<ForgedVersion>("POST", `/api/forge/${name}/${version}/${action}`);

  /**
   * Sigue los eventos de una ejecucion. Si la conexion se corta antes del evento
   * final, se reconecta con Last-Event-ID y el motor reenvia lo que falto.
   */
  async followRun(runId: string, onEvent: (event: RunEvent) => void, signal?: AbortSignal): Promise<void> {
    let lastId = 0;
    for (let attempt = 0; attempt < 20 && !signal?.aborted; attempt++) {
      try {
        const response = await this.fetchImpl(`${this.conn.baseUrl}/api/runs/${runId}/events`, {
          headers: {
            Authorization: `Bearer ${this.conn.token}`,
            ...(lastId ? { "Last-Event-ID": String(lastId) } : {}),
          },
          signal,
        });
        if (!response.ok || !response.body) throw new ApiError(response.status, "No pude seguir la ejecución");
        for await (const message of parseSse(response.body)) {
          if (message.id !== null) lastId = message.id;
          const event = JSON.parse(message.data) as RunEvent;
          onEvent(event);
          if (TERMINAL_EVENTS.has(event.type)) return;
        }
      } catch (error) {
        if (signal?.aborted) return;
        if (error instanceof ApiError && error.status === 404) throw error;
      }
      await new Promise((resolve) => setTimeout(resolve, Math.min(250 * 2 ** attempt, 4000)));
    }
  }
}
