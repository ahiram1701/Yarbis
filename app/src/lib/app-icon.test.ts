import { describe, expect, it } from "vitest";
import { BASE_ACCENT, iconKey, orbColors } from "./app-icon";
import { DEFAULT_APPEARANCE, contrast } from "./appearance";
import { orbSvg } from "./orb";

const look = { ...DEFAULT_APPEARANCE, accent: "#2563eb" };

describe("icono de la app", () => {
  it("cada opcion del orbe tiene sus colores y se lee", () => {
    expect(orbColors("orb", look)).toEqual({ background: BASE_ACCENT, ink: "#ffffff" });
    expect(orbColors("accent", look).background).toBe("#2563eb");
    expect(orbColors("dark", look).ink).toBe("#2563eb");
    const pale = orbColors("accent", { ...look, accent: "#fde047" });
    expect(contrast(pale.background!, pale.ink)).toBeGreaterThanOrEqual(3);
  });

  it("solo se vuelve a subir cuando cambia lo que lo dibuja", () => {
    const accent = { ...look, app_icon: "accent" as const };
    expect(iconKey(accent)).not.toBe(iconKey({ ...accent, accent: "#db2777" }));
    expect(iconKey(accent)).toBe(iconKey({ ...accent, font: "mono" }));
    expect(iconKey({ ...look, app_icon: "orb" })).toBe(iconKey({ ...look, app_icon: "orb", accent: "#000000" }));
    const avatar = { ...look, app_icon: "avatar" as const };
    expect(iconKey(avatar)).not.toBe(iconKey({ ...avatar, assistant_avatar: "🦊" }));
  });

  it("el orbe pequeño pierde las bobinas para leerse en la bandeja", () => {
    const colors = { background: BASE_ACCENT, ink: "#fff" };
    expect(orbSvg(512, colors).match(/<circle/g)).toHaveLength(4);
    expect(orbSvg(512, colors)).toContain("stroke-dasharray");
    expect(orbSvg(16, colors).match(/<circle/g)).toHaveLength(2);
  });
});
