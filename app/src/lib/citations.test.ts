import { describe, expect, it } from "vitest";
import { citedNumbers, hostOf, linkCitations, parseSources } from "./citations";

const OUTPUT = "Resultados (Brave Search):\n\n[1] Madrid\nURL: https://es.wikipedia.org/wiki/Madrid\ncapital\n\n[2] Clima \"hoy\"\nURL: https://www.aemet.es/x\nsol";

describe("citas", () => {
  it("lee las fuentes de los resultados de busqueda", () => {
    const sources = parseSources([OUTPUT, undefined]);
    expect(sources.get(1)).toEqual({ n: 1, title: "Madrid", url: "https://es.wikipedia.org/wiki/Madrid" });
    expect(sources.get(2)?.url).toBe("https://www.aemet.es/x");
  });

  it("convierte [n] en enlaces, sin tocar codigo, enlaces ni numeros sin fuente", () => {
    const sources = parseSources([OUTPUT]);
    const text = "Madrid es la capital [1] y hoy hace sol [2][3].\n`arr[1]` y [texto](https://x) [1](https://y)\n```\nx[2]\n```";
    const linked = linkCitations(text, sources);
    expect(linked).toContain("capital [\\[1\\]](https://es.wikipedia.org/wiki/Madrid \"Madrid\")");
    expect(linked).toContain("sol [\\[2\\]](https://www.aemet.es/x \"Clima hoy\")[3]");
    expect(linked).toContain("`arr[1]`");
    expect(linked).toContain("[1](https://y)");
    expect(linked).toContain("\nx[2]\n");
  });

  it("lista los numeros citados y el dominio", () => {
    expect(citedNumbers("a [2] b [1] c [2] d [3](x)")).toEqual([2, 1]);
    expect(hostOf("https://www.aemet.es/x")).toBe("aemet.es");
  });
});
