/**
 * Que artefactos (y que version de cada uno) ya viste en cada conversacion, para que el
 * aviso de la cabecera del chat cuente solo lo nuevo. Vive en este dispositivo.
 */
const KEY = "yarbis.artifacts-seen";
/** Conversaciones que se recuerdan: las mas recientes; las demas vuelven a empezar de cero. */
const MAX_CONVERSATIONS = 200;

type Versions = Record<string, number>;
type Seen = Record<string, Versions>;

function readAll(): Seen {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "{}") as unknown;
    return raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as Seen) : {};
  } catch {
    return {};
  }
}

/** Lo visto en una conversacion; `null` si nunca se abrio en este dispositivo. */
export function seenIn(conversationId: string): Versions | null {
  return readAll()[conversationId] ?? null;
}

/** Marca como vistos estos artefactos en su version actual. */
export function markSeen(conversationId: string, items: { id: string; version: number }[]): void {
  const all = readAll();
  const versions: Versions = { ...all[conversationId] };
  for (const item of items) versions[item.id] = Math.max(versions[item.id] ?? 0, item.version);
  // La ultima tocada al final: al recortar se van las mas antiguas.
  delete all[conversationId];
  all[conversationId] = versions;
  const ids = Object.keys(all);
  for (const id of ids.slice(0, Math.max(0, ids.length - MAX_CONVERSATIONS))) delete all[id];
  try {
    localStorage.setItem(KEY, JSON.stringify(all));
  } catch {
    // Sin almacenamiento (modo privado...): el aviso simplemente no se recuerda.
  }
}

/** Cuantos son nuevos o tienen una version que no has visto. */
export function countUnseen(items: { id: string; version: number }[], seen: Versions | null): number {
  if (!seen) return 0;
  return items.filter((item) => (seen[item.id] ?? 0) < item.version).length;
}
