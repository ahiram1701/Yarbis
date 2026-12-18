/**
 * Citas [n]: las fuentes salen de los resultados de `web_search` de la misma respuesta
 * ("[n] Titulo\nURL: https://...") y los [n] del texto se convierten en enlaces.
 */

export interface Source {
  n: number;
  title: string;
  url: string;
}

const RESULT = /^\[(\d+)\] (.+)\nURL: (https?:\/\/\S+)/gm;

export function parseSources(outputs: (string | undefined)[]): Map<number, Source> {
  const sources = new Map<number, Source>();
  for (const output of outputs) {
    if (!output) continue;
    for (const m of output.matchAll(RESULT)) {
      const n = Number(m[1]);
      if (!sources.has(n)) sources.set(n, { n, title: m[2].trim(), url: m[3] });
    }
  }
  return sources;
}

/** `[n]` (no seguido de `(` ni dentro de codigo) -> enlace Markdown a la fuente. */
export function linkCitations(text: string, sources: Map<number, Source>): string {
  if (!sources.size) return text;
  let inFence = false;
  return text
    .split("\n")
    .map((line) => {
      if (/^\s*(```|~~~)/.test(line)) inFence = !inFence;
      if (inFence) return line;
      return line
        .split(/(`[^`]*`)/)
        .map((part) =>
          part.startsWith("`")
            ? part
            : part.replace(/\[(\d+)\](?![(:\]])/g, (whole, num: string) => {
                const source = sources.get(Number(num));
                if (!source) return whole;
                const title = source.title.replace(/["\\]/g, "");
                return `[\\[${num}\\]](${source.url} "${title}")`;
              }),
        )
        .join("");
    })
    .join("\n");
}

/** Numeros citados en el texto, en orden y sin repetir. */
export function citedNumbers(text: string): number[] {
  const seen = new Set<number>();
  for (const m of text.matchAll(/\[(\d+)\](?!\()/g)) seen.add(Number(m[1]));
  return [...seen];
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}
