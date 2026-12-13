/** Agrupa conversaciones por antiguedad, como hacen los clientes de chat: Hoy, Ayer, … */

export const DATE_GROUPS = ["Hoy", "Ayer", "Últimos 7 días", "Últimos 30 días", "Más antiguas"] as const;
export type DateGroup = (typeof DATE_GROUPS)[number];

const DAY = 24 * 60 * 60 * 1000;

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

export function dateGroup(iso: string, now: Date = new Date()): DateGroup {
  const t = new Date(iso);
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
