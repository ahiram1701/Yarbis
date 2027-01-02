import type { AutomationInfo, AutomationSpec } from "../api/types";

/** Automatizaciones: «si pasa esto, avísame» (ver engine/yarbis/automations.py). */

export type TriggerKind = "hook" | "folder" | "startup" | "web" | "mcp";

export const TRIGGERS: { value: TriggerKind; label: string; hint: string }[] = [
  { value: "web", label: "Cambia una página web", hint: "Un precio, una disponibilidad, un anuncio…" },
  { value: "mcp", label: "Hay algo nuevo en un conector", hint: "Correo, agenda, tareas… Hay que tenerlo conectado en Extensiones." },
  { value: "folder", label: "Llega un archivo a una carpeta", hint: "Avisa en segundos, cuando el archivo está completo." },
  { value: "hook", label: "Otra app llama a Yarbis", hint: "Al instante. Solo desde este equipo." },
  { value: "startup", label: "Yarbis arranca", hint: "Con el inicio automático: al entrar en tu sesión." },
];

export const STATUS_LABEL: Record<AutomationInfo["status"], string> = { proposed: "Por activar", active: "Activa", paused: "En pausa" };

export const EVENT_LABEL: Record<string, string> = {
  pending: "En espera",
  running: "En marcha",
  done: "Hecho",
  failed: "Falló",
  skipped: "Descartado",
  interrupted: "Interrumpido",
};

export function triggerKind(trigger: AutomationSpec["trigger"]): TriggerKind {
  return trigger.kind === "watch" ? trigger.source : trigger.kind;
}

export function newTrigger(kind: TriggerKind): AutomationSpec["trigger"] {
  if (kind === "folder") return { kind, path: "", pattern: "*", recursive: false };
  if (kind === "web" || kind === "mcp")
    return { kind: "watch", source: kind, url: "", tool: "", args: {}, every_minutes: kind === "web" ? 15 : 5, match_line: "" };
  return { kind };
}

export function newSpec(): AutomationSpec {
  return {
    name: "",
    trigger: newTrigger("web"),
    condition: { op: "any", value: "" },
    action: { kind: "agent", prompt: "", tools: [] },
  };
}

export function specOf(rule: AutomationInfo): AutomationSpec {
  return structuredClone({ name: rule.name, trigger: rule.trigger, condition: rule.condition, action: rule.action });
}

export function everyLabel(minutes: number): string {
  if (minutes % 1440 === 0) return minutes === 1440 ? "cada día" : `cada ${minutes / 1440} días`;
  return minutes % 60 === 0 ? `cada ${minutes / 60} h` : `cada ${minutes} min`;
}

/** Que vigila, dicho entero: es lo que se aprueba al activar. */
export function describeTrigger(rule: Pick<AutomationSpec, "trigger" | "condition">): string {
  const { trigger, condition } = rule;
  let text: string;
  if (trigger.kind === "hook") text = "Cuando otra app de este equipo llame a Yarbis";
  else if (trigger.kind === "startup") text = "Cuando Yarbis arranque";
  else if (trigger.kind === "folder") {
    const files = trigger.pattern === "*" ? "un archivo" : `un archivo ${trigger.pattern}`;
    text = `Cuando llegue o cambie ${files} en ${trigger.path}${trigger.recursive ? " (con subcarpetas)" : ""}`;
  } else {
    const args = Object.keys(trigger.args).length ? ` con ${JSON.stringify(trigger.args)}` : "";
    const what = trigger.source === "web" ? trigger.url : `${trigger.tool}${args}`;
    text = `Cuando cambie ${what}, mirando ${everyLabel(trigger.every_minutes)}`;
    if (trigger.match_line) text += `, solo las líneas con «${trigger.match_line}»`;
  }
  if (condition?.op === "contains") text += `, si contiene «${condition.value}»`;
  if (condition?.op === "above") text += `, si supera ${condition.value}`;
  if (condition?.op === "below") text += `, si baja de ${condition.value}`;
  return `${text}.`;
}

export function describeAction(rule: Pick<AutomationSpec, "action">): string {
  const { kind, prompt } = rule.action;
  if (kind === "notify") return prompt.trim() ? `Te avisa: «${prompt.trim()}»` : "Te avisa.";
  return `Yarbis lo lee y te cuenta: ${prompt.trim()}`;
}

export function describeAccess(rule: Pick<AutomationSpec, "action" | "trigger">): string {
  if (rule.action.kind === "notify") return "No usa el modelo ni lee nada más.";
  const tools = rule.action.tools;
  const folder = rule.trigger.kind === "folder" ? "esa carpeta" : "tu carpeta de trabajo";
  return `Solo puede leer: archivos de ${folder}${tools.length ? ` y ${tools.join(", ")}` : ""}. No escribe ni envía nada.`;
}

const MARK = /^\[Automatización «(.+?)», ([^\]]+)\]\n([\s\S]*?)\n\n\(Disparo automático:/;

/** Mensaje con el que se dispara una regla (se pinta como marca, no como burbuja tuya). */
export function parseAutomation(text: string): { name: string; instruction: string } | null {
  const match = MARK.exec(text);
  return match ? { name: match[1]!, instruction: match[3]!.trim() } : null;
}

export function proposedId(output: string | undefined): string | null {
  return /\(id=([0-9a-f]{32})\)/.exec(output ?? "")?.[1] ?? null;
}
