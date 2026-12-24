import type { Message, PermissionRequested, RunEvent } from "../api/types";

export interface ToolCallView {
  id: string;
  name: string;
  input: Record<string, unknown>;
  output?: string;
  isError?: boolean;
  status: "running" | "done" | "error";
}

export interface SubagentView {
  id: string;
  type: string;
  task: string;
  text: string;
  tools: string[];
  status: "running" | "done";
}

/** Adjunto de un mensaje del usuario: ficha (documento) o miniatura (imagen). */
export interface UserAttachment {
  name: string;
  mediaType: string;
  image?: string; // data URL
}

export type ChatItem =
  | { kind: "user"; key: string; text: string; attachments?: UserAttachment[]; at?: string }
  | {
      kind: "assistant";
      key: string;
      text: string;
      thinking: string;
      tools: ToolCallView[];
      agents?: SubagentView[];
      streaming: boolean;
      /** Hora ISO del mensaje (si se conoce). */
      at?: string;
    }
  | { kind: "notice"; key: string; tone: "error" | "info"; text: string };

/** Mensaje tuyo que espera a que Yarbis acabe el paso que esta haciendo. */
export interface QueuedMessageView {
  id: string;
  text: string;
  attachments: UserAttachment[];
}

export interface ChatState {
  /** Lo que has escrito con la ejecucion en marcha y aun no ha leido. */
  queue: QueuedMessageView[];
  items: ChatItem[];
  runId: string | null;
  /** Indice del item de asistente que recibe los deltas, o null. */
  draft: number | null;
  permissions: PermissionRequested[];
  usage: { input: number; output: number };
  /** Ultimo artefacto creado o cambiado en esta sesion (para abrir el panel). */
  artifact?: { id: string; version: number };
}

export const emptyChat: ChatState = { queue: [], items: [], runId: null, draft: null, permissions: [], usage: { input: 0, output: 0 } };

let keySeq = 0;
const nextKey = (prefix: string) => `${prefix}-${++keySeq}`;

/** Resultado que se muestra en una herramienta que se quedo a medias. */
const INTERRUPTED = "Interrumpida: no llegó a terminar.";

/** Texto y adjuntos de un mensaje del usuario. */
export function userContent(message: Message): { text: string; attachments: UserAttachment[] } {
  let text = "";
  const attachments: UserAttachment[] = [];
  for (const block of message.content) {
    if (block.type === "text") text += block.text;
    else if (block.type === "document") attachments.push({ name: block.name, mediaType: block.media_type });
    else if (block.type === "image")
      attachments.push({ name: block.name ?? "imagen", mediaType: block.media_type, image: `data:${block.media_type};base64,${block.data}` });
  }
  return { text, attachments };
}

/** Convierte el historial persistido en items de chat. */
export function fromMessages(messages: Message[], times: string[] = []): ChatItem[] {
  const items: ChatItem[] = [];
  const tools = new Map<string, ToolCallView>();
  for (const [index, message] of messages.entries()) {
    const at = times[index];
    if (message.role === "user") {
      const { text, attachments } = userContent(message);
      for (const block of message.content) {
        if (block.type === "tool_result") {
          const view = tools.get(block.tool_use_id);
          if (view) {
            view.output = block.content;
            view.isError = block.is_error ?? false;
            view.status = view.isError ? "error" : "done";
          }
        }
      }
      if (text) items.push({ kind: "user", key: nextKey("u"), text, ...(attachments.length ? { attachments } : {}), ...(at ? { at } : {}) });
      continue;
    }
    const item: ChatItem = { kind: "assistant", key: nextKey("a"), text: "", thinking: "", tools: [], streaming: false, ...(at ? { at } : {}) };
    for (const block of message.content) {
      if (block.type === "text") item.text += block.text;
      else if (block.type === "thinking") item.thinking += block.text;
      else if (block.type === "tool_use") {
        const view: ToolCallView = { id: block.id, name: block.name, input: block.input ?? {}, status: "running" };
        tools.set(block.id, view);
        item.tools.push(view);
      }
    }
    items.push(item);
  }
  // Se detuvo o se cerro a medias: sin esto la tarjeta giraria para siempre.
  for (const view of tools.values()) {
    if (view.status === "running") Object.assign(view, { status: "error", isError: true, output: INTERRUPTED });
  }
  return items;
}

function updateDraft(state: ChatState, update: (item: Extract<ChatItem, { kind: "assistant" }>) => void): ChatState {
  const items = [...state.items];
  let draft = state.draft;
  if (draft === null || items[draft]?.kind !== "assistant") {
    items.push({ kind: "assistant", key: nextKey("a"), text: "", thinking: "", tools: [], streaming: true, at: new Date().toISOString() });
    draft = items.length - 1;
  }
  const current = items[draft] as Extract<ChatItem, { kind: "assistant" }>;
  const copy = { ...current, tools: [...current.tools] };
  update(copy);
  items[draft] = copy;
  return { ...state, items, draft };
}

export function applyEvent(state: ChatState, event: RunEvent): ChatState {
  switch (event.type) {
    case "run.started":
      return { ...state, runId: event.run_id, draft: null };
    case "text.delta":
      return updateDraft(state, (d) => (d.text += event.text));
    case "thinking.delta":
      return updateDraft(state, (d) => (d.thinking += event.text));
    case "tool.call.started": {
      // Normalmente la tarjeta ya existe (la creo message.completed con el tool_use).
      if (state.items.some((i) => i.kind === "assistant" && i.tools.some((t) => t.id === event.call_id))) return state;
      return updateDraft(state, (d) =>
        d.tools.push({ id: event.call_id, name: event.name, input: event.input, status: "running" }),
      );
    }
    case "tool.call.finished": {
      const items = state.items.map((item) => {
        if (item.kind !== "assistant" || !item.tools.some((t) => t.id === event.call_id)) return item;
        return {
          ...item,
          tools: item.tools.map((t) =>
            t.id === event.call_id
              ? { ...t, output: event.output, isError: event.is_error ?? false, status: event.is_error ? ("error" as const) : ("done" as const) }
              : t,
          ),
        };
      });
      return { ...state, items };
    }
    case "subagent.event": {
      const inner = event.event as { type?: string; agent_type?: string; task?: string; text?: string; name?: string };
      return updateDraft(state, (d) => {
        const agents = [...(d.agents ?? [])];
        let index = agents.findIndex((a) => a.id === event.agent_id);
        if (index === -1) {
          agents.push({ id: event.agent_id, type: inner.agent_type ?? "agente", task: inner.task ?? "", text: "", tools: [], status: "running" });
          index = agents.length - 1;
        }
        const agent = { ...agents[index]!, tools: [...agents[index]!.tools] };
        if (inner.type === "text.delta") agent.text += inner.text ?? "";
        else if (inner.type === "tool.call.started" && inner.name) agent.tools.push(inner.name);
        else if (inner.type === "subagent.finished") agent.status = "done";
        agents[index] = agent;
        d.agents = agents;
      });
    }
    case "artifact.updated":
      return { ...state, artifact: { id: event.artifact_id, version: event.version } };
    case "permission.requested":
      return { ...state, permissions: [...state.permissions, event] };
    case "permission.resolved":
      return { ...state, permissions: state.permissions.filter((p) => p.request_id !== event.request_id) };
    case "message.completed": {
      if (event.message.role !== "assistant") return state;
      const uses = (event.message.content ?? []).filter((b) => b.type === "tool_use");
      if (state.draft === null && !uses.length) return state;
      const withTools = updateDraft(state, (d) => {
        for (const b of uses) {
          if (b.type === "tool_use" && !d.tools.some((t) => t.id === b.id))
            d.tools.push({ id: b.id, name: b.name, input: b.input ?? {}, status: "running" });
        }
        d.streaming = false;
      });
      return { ...withTools, draft: null };
    }
    case "context.compacted": {
      // Un solo aviso, que pasa de «resumiendo» a «hecho».
      const text =
        event.status === "started"
          ? "Resumiendo lo anterior para que quepa…"
          : event.status === "done"
            ? "La conversación es larga: Yarbis trabaja con un resumen de lo anterior. Tú sigues viéndolo todo."
            : "La conversación es larga y no se pudo resumir: Yarbis solo tiene presente lo más reciente.";
      const last = state.items.at(-1);
      const items = event.status !== "started" && last?.kind === "notice" ? state.items.slice(0, -1) : state.items;
      return { ...state, draft: null, items: [...items, { kind: "notice", key: nextKey("n"), tone: "info", text }] };
    }
    case "message.queued":
      if (state.queue.some((q) => q.id === event.queued_id)) return state;
      return { ...state, queue: [...state.queue, { id: event.queued_id, ...userContent(event.message as Message) }] };
    case "message.delivered": {
      const { text, attachments } = userContent(event.message as Message);
      const next = addUserMessage(state, text, attachments);
      return { ...next, draft: null, queue: state.queue.filter((q) => q.id !== event.queued_id) };
    }
    case "message.unqueued":
      return { ...state, queue: state.queue.filter((q) => q.id !== event.queued_id) };
    case "usage":
      return {
        ...state,
        usage: {
          input: state.usage.input + (event.input_tokens ?? 0),
          output: state.usage.output + (event.output_tokens ?? 0),
        },
      };
    case "run.finished":
    case "run.cancelled":
    case "run.failed": {
      const items = state.items.map((item) => {
        if (item.kind !== "assistant") return item;
        const halfway = item.tools.some((t) => t.status === "running");
        if (!item.streaming && !halfway) return item;
        const tools = item.tools.map((t) => (t.status === "running" ? { ...t, status: "error" as const, isError: true, output: INTERRUPTED } : t));
        return { ...item, streaming: false, tools };
      });
      if (event.type === "run.failed") items.push({ kind: "notice", key: nextKey("n"), tone: "error", text: event.error });
      if (event.type === "run.cancelled") items.push({ kind: "notice", key: nextKey("n"), tone: "info", text: "Cancelado." });
      return { ...state, items, runId: null, draft: null, permissions: [], queue: [] };
    }
    default:
      return state;
  }
}

export function addUserMessage(state: ChatState, text: string, attachments?: UserAttachment[]): ChatState {
  const item: ChatItem = { kind: "user", key: nextKey("u"), text, ...(attachments?.length ? { attachments } : {}), at: new Date().toISOString() };
  return { ...state, items: [...state.items, item] };
}

/** Quita lo que vino tras el ultimo mensaje del usuario (la respuesta que se va a regenerar). */
export function dropLastTurn(state: ChatState): ChatState {
  const last = state.items.findLastIndex((item) => item.kind === "user");
  if (last < 0) return state;
  return { ...state, items: state.items.slice(0, last + 1) };
}

/** Cambia el texto de tu ultimo mensaje y quita lo que vino despues (se vuelve a ejecutar). */
export function editLastTurn(state: ChatState, text: string): ChatState {
  const last = state.items.findLastIndex((item) => item.kind === "user");
  if (last < 0) return state;
  const item = state.items[last] as Extract<ChatItem, { kind: "user" }>;
  return { ...state, items: [...state.items.slice(0, last), { ...item, text, at: new Date().toISOString() }] };
}

const DAY_MS = 86_400_000;

/** Etiqueta del dia de un mensaje: Hoy, Ayer, nombre del dia (esta semana) o fecha. */
export function dayLabel(iso: string, now = new Date()): string {
  const date = new Date(iso);
  const startOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOf(now) - startOf(date)) / DAY_MS);
  if (days === 0) return "Hoy";
  if (days === 1) return "Ayer";
  if (days > 1 && days < 7) {
    const name = date.toLocaleDateString("es", { weekday: "long" });
    return name.charAt(0).toUpperCase() + name.slice(1);
  }
  return date.toLocaleDateString("es", { day: "numeric", month: "short", ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
}

/** Fecha y hora de un mensaje: «Hoy · 13:05», «Ayer · 13:05», «18 dic · 13:05» (con el ano si no es este). */
export function timeLabel(iso: string, now = new Date()): string {
  const date = new Date(iso);
  const time = date.toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit" });
  const startOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOf(now) - startOf(date)) / DAY_MS);
  const day =
    days === 0
      ? "Hoy"
      : days === 1
        ? "Ayer"
        : date.toLocaleDateString("es", { day: "numeric", month: "short", ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
  return `${day} · ${time}`;
}

/** Clave del dia (AAAA-MM-DD local) para poner separadores entre dias. */
export function dayKey(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
}
