import { describe, expect, it } from "vitest";
import { FRAME_CSP, artifactExtension, escapeScript, htmlDocument, reactDocument, svgDocument } from "./artifact-frame";

describe("artifact-frame", () => {
  it("antepone la CSP sin red a html y svg", () => {
    for (const doc of [htmlDocument("<p>x</p>"), svgDocument("<svg></svg>")]) {
      expect(doc).toContain(`content="${FRAME_CSP}"`);
      expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("<p>x</p>") === -1 ? doc.length : doc.indexOf("<p>x</p>"));
    }
    expect(FRAME_CSP).toContain("default-src 'none'");
    expect(FRAME_CSP).not.toContain("connect-src");
  });

  it("no deja que el codigo cierre su etiqueta script", () => {
    expect(escapeScript('a = "</script><img src=x>"')).toBe('a = "<\\/script><img src=x>"');
    const doc = reactDocument('var s = "</SCRIPT>";', { react: "module.exports = {};" });
    expect(doc.match(/<\/script>/gi)).toHaveLength(2); // puente + componente
    expect(doc).toContain('defs["react"]');
  });

  it("elige la extension de descarga", () => {
    expect(artifactExtension("code:python")).toBe("py");
    expect(artifactExtension("code:go")).toBe("go");
    expect(artifactExtension("react")).toBe("jsx");
    expect(artifactExtension("raro")).toBe("txt");
  });
});
