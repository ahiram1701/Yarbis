import { afterEach, describe, expect, it } from "vitest";
import { DEFAULT_APPEARANCE, PRESETS, applyAppearance, cachedAppearance, contrast, cssVariables, onAccent } from "./appearance";

describe("apariencia", () => {
  afterEach(() => localStorage.clear());

  it("el texto sobre el acento siempre se lee (WCAG >= 3, botones)", () => {
    expect(onAccent("#c96442")).toBe("#ffffff");
    expect(onAccent("#ffd400")).toBe("#111111"); // amarillo: texto oscuro
    for (const c of ["#a3e635", "#fde047", "#67e8f9"]) expect(contrast(c, onAccent(c))).toBeGreaterThanOrEqual(3);
    for (const preset of PRESETS) {
      for (const palette of [preset.light, preset.dark]) {
        const best = onAccent(palette.accent);
        expect(contrast(palette.accent, best)).toBeGreaterThanOrEqual(3);
      }
    }
  });

  it("los temas tienen texto legible sobre su fondo", () => {
    for (const preset of PRESETS) {
      expect(contrast(preset.light.fg, preset.light.bg)).toBeGreaterThanOrEqual(7);
      expect(contrast(preset.dark.fg, preset.dark.bg)).toBeGreaterThanOrEqual(7);
      expect(contrast(preset.light.muted, preset.light.bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(preset.dark.muted, preset.dark.bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("acento propio, densidad, ancho y tipografia van a variables CSS", () => {
    const vars = cssVariables({ ...DEFAULT_APPEARANCE, accent: "#2563eb", density: "compact", chat_width: "wide", font: "mono" }, true);
    expect(vars["--color-accent"]).toBe("#2563eb");
    expect(vars["--color-bg"]).toBe(PRESETS[0]!.dark.bg);
    expect(vars["--spacing"]).toBe("0.2rem");
    expect(vars["--chat-max-width"]).toBe("64rem");
    expect(vars["--font-sans"]).toContain("monospace");
  });

  it("se aplica al documento y se recuerda para el siguiente arranque", () => {
    applyAppearance({ theme: "dark", preset: "bosque", font_scale: 1.2 });
    const root = document.documentElement;
    expect(root.dataset.theme).toBe("dark");
    expect(root.style.getPropertyValue("--color-bg")).toBe(PRESETS.find((p) => p.id === "bosque")!.dark.bg);
    expect(root.style.fontSize).toBe("19.2px");
    expect(cachedAppearance().preset).toBe("bosque");
    applyAppearance({ preset: "oceano" }, { persist: false });
    expect(cachedAppearance().preset).toBe("bosque");
  });
});
