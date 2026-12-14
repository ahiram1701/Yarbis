/** Agrupa conversaciones por antiguedad, como hacen los clientes de chat: Hoy, Ayer, … */

export const DATE_GROUPS = ["Hoy", "Ayer", "Últimos 7 días", "Últimos 30 días", "Más antiguas"] as const;
export type DateGroup = (typeof DATE_GROUPS)[number];

const DAY = 24 * 60 * 60 * 1000;

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

export function dateGroup(iso: string, now: Date = new Date()): DateGroup {
  const t = parseEngineDate(iso);
  if (Number.isNaN(t.getTime())) return "Más antiguas";
  const days = Math.round((startOfDay(now) - startOfDay(t)) / DAY);
  if (days <= 0) return "Hoy";
  if (days === 1) return "Ayer";
  if (days < 7) return "Últimos 7 días";
  if (days < 30) return "Últimos 30 días";
  return "Más antiguas";
}

/** Mantiene el orden de entrada dentro de cada grupo y omite los grupos vacios. */
export function groupByDate<T extends { updated_at: string }>(
  items: T[],
  now: Date = new Date(),
): { group: DateGroup; items: T[] }[] {
  const buckets = new Map<DateGroup, T[]>();
  for (const item of items) {
    const g = dateGroup(item.updated_at, now);
    buckets.set(g, [...(buckets.get(g) ?? []), item]);
  }
  return DATE_GROUPS.filter((g) => buckets.has(g)).map((g) => ({ group: g, items: buckets.get(g)! }));
}

/** Busqueda sin distinguir mayusculas ni tildes ("cancion" encuentra "Canción"). */
export function normalize(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

/** Fecha del motor: SQLite la devuelve sin zona, pero siempre es UTC. */
export function parseEngineDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`);
}

/** "ahora", "hace 5 min", "hace 3 h", "ayer" o la fecha corta. */
export function relativeTime(iso: string, now: Date = new Date()): string {
  const t = parseEngineDate(iso);
  if (Number.isNaN(t.getTime())) return "";
  const minutes = Math.floor((now.getTime() - t.getTime()) / 60_000);
  if (minutes < 1) return "ahora";
  if (minutes < 60) return `hace ${minutes} min`;
  const days = Math.round((startOfDay(now) - startOfDay(t)) / DAY);
  if (days <= 0) return `hace ${Math.floor(minutes / 60)} h`;
  if (days === 1) return "ayer";
  return t.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
