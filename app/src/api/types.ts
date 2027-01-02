import type { components } from "./schema";

type S = components["schemas"];

/**
 * En OpenAPI los campos con valor por defecto son opcionales, pero el motor
 * siempre los envia en las respuestas: aqui los marcamos como presentes.
 */
type Out<T> = { [K in keyof T]-?: Exclude<T[K], undefined> };

export type ConversationInfo = S["ConversationInfo"];
export type SearchHit = S["SearchHit"];
export type ConversationDetail = Omit<S["ConversationDetail"], "messages"> & { messages: Message[] };
export type ConversationCreate = Partial<S["ConversationCreate"]>;
export type ConversationPatch = S["ConversationPatch"];
export type Message = Out<S["Message"]>;
export type ContentBlock = Message["content"][number];
export type TextBlock = S["TextBlock"];
export type ThinkingBlock = S["ThinkingBlock"];
export type ToolUseBlock = S["ToolUseBlock"];
export type ToolResultBlock = S["ToolResultBlock"];
export type ProviderSettings = Out<S["ProviderSettings"]>;
export type PermissionSettings = Out<S["PermissionSettings"]>;
export type Settings = Omit<Out<S["Settings"]>, "providers" | "permissions" | "proactive" | "automations" | "telegram" | "memory" | "remote" | "appearance" | "voice" | "web" | "images"> & {
  providers: ProviderSettings[];
  permissions: PermissionSettings;
  proactive: Omit<Out<S["ProactiveSettings"]>, "tasks"> & { tasks: Out<S["ScheduledTask"]>[] };
  automations: Out<S["AutomationSettings"]>;
  telegram: Out<S["TelegramSettings"]>;
  memory: Out<S["MemorySettings"]>;
  remote: Out<S["RemoteSettings"]>;
  appearance: Out<S["AppearanceSettings"]>;
  voice: Out<S["VoiceSettings"]>;
  web: Out<S["WebSettings"]>;
  images: Out<S["ImageSettings"]>;
};
export type SettingsView = { settings: Settings; secrets: S["SecretStatus"][] };
export type ToolInfo = S["ToolInfo"];
export type Health = S["Health"];
export type UpdateStatus = Out<S["UpdateStatus"]>;
export type UpdateReport = Partial<S["UpdateReport"]>;
export type FileChange = S["FileChange"];
export type MemoryEntry = Out<S["MemoryEntry"]>;
export type ForgedVersion = Out<S["ForgedVersion"]>;
export type McpServerConfig = S["McpServerConfig"];
export type McpServerStatus = Out<S["McpServerStatus"]>;
export type CatalogEntry = Out<S["CatalogEntry"]>;
export type SkillInfo = S["SkillInfo"];
export type AttachmentInfo = Out<S["AttachmentInfo"]>;
export type ArtifactInfo = Out<S["ArtifactInfo"]>;
export type NotificationInfo = Out<S["NotificationInfo"]>;
export type ScheduledTask = Out<S["ScheduledTask"]>;
export type FollowupInfo = Out<S["FollowupInfo"]>;
export type FollowupKind = FollowupInfo["kind"];
export type FollowupCreate = S["FollowupCreate"];
export type FollowupPatch = Partial<S["FollowupPatch"]>;
export type AutomationTrigger = S["HookTrigger"] | Out<S["FolderTrigger"]> | S["StartupTrigger"] | Out<S["WatchTrigger"]>;
export type AutomationSpec = { name: string; trigger: AutomationTrigger; condition?: Out<S["Condition"]>; action: Out<S["Action"]> };
export type AutomationInfo = Omit<Out<S["AutomationInfo"]>, keyof AutomationSpec> & AutomationSpec;
export type AutomationEventInfo = Out<S["AutomationEventInfo"]>;
export type AutomationsStatus = Out<S["AutomationsStatus"]>;
export type AutomationSecret = S["AutomationSecret"];
export type ScheduledTaskStatus = Out<S["ScheduledTaskStatus"]>;
export type TelegramStatus = Out<S["TelegramStatus"]>;
export type RemoteStatus = Out<S["RemoteStatus"]>;
export type ModelInfo = Out<S["ModelInfo"]>;
export type ProviderModels = Omit<Out<S["ProviderModels"]>, "models"> & { models: ModelInfo[] };

/** Cambios que avisa el motor por /api/events (de este u otro dispositivo). */
export interface EngineEvent {
  /** conversation.created|updated|deleted, message.created, run.started|finished,
   * permission.requested|resolved, notification.created|read, settings.updated,
   * followup.changed, automation.changed, app.update.changed|install;
   * y locales: resync (se reconecto: recarga) y unauthorized (token revocado). */
  type: string;
  conversation_id?: string;
  run_id?: string;
  notification_id?: number;
}
export type ImportReport = Out<S["ImportReport"]>;
export type ArtifactDetail = Out<S["ArtifactDetail"]>;
export type ArtifactPatch = S["ArtifactPatch"];
export type ArtifactShare = Out<S["ArtifactShare"]>;
export type ProjectInfo = Omit<Out<S["ProjectInfo"]>, "files"> & { files: AttachmentInfo[] };
export type PluginInfo = Out<S["PluginInfo"]>;
export type Mode = S["PermissionSettings"]["mode"];

export type RunStarted = S["RunStarted"];
export type TextDelta = S["TextDelta"];
export type ThinkingDelta = S["ThinkingDelta"];
export type ToolCallStarted = S["ToolCallStarted"];
export type ToolCallFinished = S["ToolCallFinished"];
export type PermissionRequested = S["PermissionRequested"];
export type PermissionResolved = S["PermissionResolved"];
export type MessageCompleted = S["MessageCompleted"];
export type MessageQueued = S["MessageQueued"];
export type MessageDelivered = S["MessageDelivered"];
export type MessageUnqueued = S["MessageUnqueued"];
export type Usage = S["Usage"];
export type SubagentEvent = S["SubagentEvent"];
export type ContextCompacted = S["ContextCompacted"];
export type RunFinished = S["RunFinished"];
export type RunFailed = S["RunFailed"];
export type RunCancelled = S["RunCancelled"];
export type ArtifactUpdated = S["ArtifactUpdated"];

export type RunEvent =
  | RunStarted
  | TextDelta
  | ThinkingDelta
  | ToolCallStarted
  | ToolCallFinished
  | PermissionRequested
  | PermissionResolved
  | MessageCompleted
  | MessageQueued
  | MessageDelivered
  | MessageUnqueued
  | Usage
  | SubagentEvent
  | ArtifactUpdated
  | ContextCompacted
  | RunFinished
  | RunFailed
  | RunCancelled;

export const TERMINAL_EVENTS = new Set(["run.finished", "run.failed", "run.cancelled"]);

export const MODES: { value: Mode; label: string; hint: string }[] = [
  { value: "plan", label: "Plan", hint: "Solo lectura" },
  { value: "ask", label: "Preguntar", hint: "Pide permiso para todo lo que no sea leer" },
  { value: "accept_edits", label: "Aceptar ediciones", hint: "Edita el workspace sin preguntar" },
  { value: "auto", label: "Auto", hint: "Solo pregunta acciones externas o criticas" },
  { value: "full", label: "Todo permitido", hint: "No pregunta nada: ni la web ni el ratón y el teclado" },
];

/**
 * Modo que se muestra en el selector. «proactive» ya no se elige a mano: es el modo interno
 * de lo que Yarbis hace solo (seguimientos y tareas); en un chat equivale a «Preguntar».
 */
export function chatMode(mode: Mode): Mode {
  return mode === "proactive" ? "ask" : mode;
}

export type AppIconStatus = S["AppIconStatus"];

export type VoiceSettings = Out<S["VoiceSettings"]>;
export type VoiceStatus = Out<S["VoiceStatus"]>;
export type WakeResult = Out<S["WakeResult"]>;
export type WebSettings = Out<S["WebSettings"]>;
export type ImageSettings = Out<S["ImageSettings"]>;
