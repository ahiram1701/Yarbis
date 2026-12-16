/** Busqueda de texto dentro del DOM de la conversacion (resaltado con CSS Custom Highlight API). */

/** Minusculas y sin tildes, para buscar sin importar acentos. */
export function fold(text: string): string {
  return text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

/**
 * `fold` que recuerda de donde sale cada caracter: `map[i]` es la posicion en `text` del
 * caracter `i` de `folded`. Hace falta porque quitar tildes o separar ligaduras cambia las
 * posiciones, y el resaltado se pinta sobre el texto original.
 */
export function foldMap(text: string): { folded: string; map: number[] } {
  let folded = "";
  const map: number[] = [];
  let i = 0;
  for (const ch of text) {
    const piece = fold(ch);
    for (let k = 0; k < piece.length; k++) map.push(i);
    folded += piece;
    i += ch.length;
  }
  map.push(i); // fin del texto: para cerrar un rango que acaba en el ultimo caracter
  return { folded, map };
}

/** Posiciones [inicio, fin) de cada aparicion de `query` en `text`, sin importar tildes ni mayusculas. */
export function findInText(text: string, query: string): Array<[number, number]> {
  const q = fold(query.trim());
  if (q.length < 2) return [];
  const { folded, map } = foldMap(text);
  const out: Array<[number, number]> = [];
  for (let at = folded.indexOf(q); at >= 0; at = folded.indexOf(q, at + q.length)) {
    out.push([map[at]!, map[at + q.length]!]);
  }
  return out;
}

/**
 * Rangos del DOM con cada aparicion de `query` dentro de `root`. Une los nodos de texto, asi
 * que encuentra palabras partidas por negritas, enlaces o codigo en linea.
 */
export function findRanges(root: Element, query: string): Range[] {
  const nodes: Text[] = [];
  const starts: number[] = [];
  let text = "";
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    nodes.push(node as Text);
    starts.push(text.length);
    text += node.nodeValue ?? "";
  }
  if (!nodes.length) return [];
  // Nodo y desplazamiento de una posicion del texto unido (busqueda binaria).
  const locate = (pos: number, end: boolean): [Text, number] => {
    let lo = 0;
    let hi = nodes.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      // Un final justo en el borde pertenece al nodo anterior.
      if (end ? starts[mid]! < pos : starts[mid]! <= pos) lo = mid;
      else hi = mid - 1;
    }
    return [nodes[lo]!, pos - starts[lo]!];
  };
  return findInText(text, query).map(([from, to]) => {
    const range = document.createRange();
    range.setStart(...locate(from, false));
    range.setEnd(...locate(to, true));
    return range;
  });
}

/** El navegador puede pintar resaltados sin tocar el DOM (Chrome 105+, Safari 17.2+, Firefox 140+). */
export const canHighlight = (): boolean => typeof CSS !== "undefined" && "highlights" in CSS && typeof Highlight !== "undefined";
