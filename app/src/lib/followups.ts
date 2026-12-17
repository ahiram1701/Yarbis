import type { FollowupInfo, FollowupKind } from "../api/types";

/** Seguimientos: Yarbis vuelve a una conversacion cuando toca (ver engine/yarbis/followups.py). */

export const FOLLOWUP_KINDS: { value: FollowupKind; label: string; hint: string }[] = [
  { value: "remind", label: "Recordar o preguntar", hint: "Te escribe una o dos frases: «¿Cómo te fue…?»" },
  { value: "check", label: "Revisar y avisar si hay algo nuevo", hint: "Si no hay novedades no dice nada." },
  { value: "continue", label: "Seguir trabajando", hint: "Da el siguiente paso; lo que no sea leer espera tu permiso." },
];

export const KIND_SHORT: Record<FollowupKind, string> = { remind: "Recordar", check: "Revisar", continue: "Seguir" };

/** Respuesta de una revision sin novedades (el motor la borra; aqui no se pinta mientras llega). */
export const SILENT = "[[SIN NOVEDADES]]";

export function isSilentAnswer(text: string): boolean {
  const t = text.trim().replace(/\.$/, "").trim();
  // Tambien a medio llegar («[[SIN NOV…»), para que no parpadee en pantalla.
  return t === SILENT || (t.startsWith("[[") && SILENT.startsWith(t));
}

const TRIGGER = /^\[Seguimiento #(\d+) · ([^\]]+)\] ([\s\S]*?)(?:\n\n\(Seguimiento automatico:[\s\S]*\))?$/;

/** Mensaje disparador de un seguimiento (se pinta como marca, no como burbuja tuya). */
export function parseTrigger(text: string): { id: number; label: string; instruction: string } | null {
  const match = TRIGGER.exec(text);
  return match ? { id: Number(match[1]), label: match[2]!, instruction: match[3]!.trim() } : null;
}

const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();

/** «hoy 18:00», «mañana 9:00», «vie 19 dic 18:00». */
export function whenLabel(value: string | Date, now = new Date()): string {
  const date = typeof value === "string" ? new Date(value) : value;
  const time = date.toLocaleTimeString("es", { hour: "numeric", minute: "2-digit" });
  if (sameDay(date, now)) return `hoy ${time}`;
  const tomorrow = new Date(now);
  tomorrow.setDate(now.getDate() + 1);
  if (sameDay(date, tomorrow)) return `mañana ${time}`;
  const day = date.toLocaleDateString("es", { weekday: "short", day: "numeric", month: "short" }).replace(/\./g, "");
  return `${day} ${time}`;
}

export function repeatLabel(info: Pick<FollowupInfo, "repeat_minutes" | "until_done" | "until_at">): string {
  const parts: string[] = [];
  const m = info.repeat_minutes;
  if (m) parts.push(m % 1440 === 0 ? (m === 1440 ? "cada día" : `cada ${m / 1440} días`) : m % 60 === 0 ? `cada ${m / 60} h` : `cada ${m} min`);
  if (info.until_done) parts.push("hasta lograrlo");
  if (info.until_at) parts.push(`hasta ${whenLabel(info.until_at)}`);
  return parts.join(" · ");
}

/** Atajos de «cuándo» del diálogo. */
export function presets(now = new Date()): { label: string; at: Date }[] {
  const at = (days: number, hour: number) => {
    const d = new Date(now);
    d.setDate(d.getDate() + days);
    d.setHours(hour, 0, 0, 0);
    return d;
  };
  const list = [{ label: "En 1 hora", at: new Date(now.getTime() + 3600_000) }];
  if (now.getHours() < 17) list.push({ label: "Esta tarde", at: at(0, 18) });
  list.push({ label: "Mañana 9:00", at: at(1, 9) });
  const monday = (8 - now.getDay()) % 7 || 7;
  list.push({ label: "El lunes 9:00", at: at(monday, 9) });
  return list;
}

/** Valor de un <input type="datetime-local"> para una fecha (hora local). */
export function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
