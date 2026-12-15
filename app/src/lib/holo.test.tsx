import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Avatar } from "../components/Avatar";
import { BootSequence } from "../components/BootSequence";
import { HoloBackdrop } from "../components/HoloBackdrop";
import { HudStatus, linkQuality, shortCount } from "../components/HudStatus";
import type { ApiClient } from "../api/client";
import { DEFAULT_APPEARANCE, HOLO_PALETTES, PRESETS, applyAppearance, contrast, cssVariables, resolvedAccent } from "./appearance";

describe("tema Holograma", () => {
  afterEach(() => {
    act(() => applyAppearance(DEFAULT_APPEARANCE));
    sessionStorage.clear();
    localStorage.clear();
  });

  it("activa los efectos HUD solo con el preset holo", () => {
    applyAppearance({ ...DEFAULT_APPEARANCE, preset: "holo", theme: "dark" });
    expect(document.documentElement.dataset.fx).toBe("holo");
    applyAppearance({ ...DEFAULT_APPEARANCE, preset: "oled" });
    expect(document.documentElement.dataset.fx).toBeUndefined();
  });

  it("el texto se lee sobre el fondo en claro y oscuro", () => {
    const holo = PRESETS.find((p) => p.id === "holo")!;
    for (const palette of [holo.light, holo.dark]) {
      expect(contrast(palette.fg, palette.bg)).toBeGreaterThanOrEqual(7);
      expect(contrast(palette.muted, palette.bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("fondo animado, anillos del orbe y arranque una vez por sesion", () => {
    act(() => applyAppearance({ ...DEFAULT_APPEARANCE, preset: "holo", theme: "dark" }));
    const { unmount } = render(
      <>
        <HoloBackdrop />
        <Avatar size={56} live />
        <BootSequence />
      </>,
    );
    expect(screen.getByTestId("holo-backdrop")).toBeInTheDocument();
    expect(screen.getByTestId("hud-rings")).toBeInTheDocument();
    expect(screen.getByTestId("boot-sequence")).toHaveTextContent("Yarbis en línea");
    unmount();
    // Segunda vez en la misma sesion: sin arranque.
    render(<BootSequence />);
    expect(screen.queryByTestId("boot-sequence")).toBeNull();
  });

  it("sin arranque con animaciones apagadas y sin efectos en otros temas", () => {
    act(() => applyAppearance({ ...DEFAULT_APPEARANCE, preset: "holo", animations: "off" }));
    render(<BootSequence />);
    expect(screen.queryByTestId("boot-sequence")).toBeNull();
    act(() => applyAppearance(DEFAULT_APPEARANCE));
    render(<HoloBackdrop />);
    expect(screen.queryByTestId("holo-backdrop")).toBeNull();
  });

  it("cada tono se lee bien en claro y oscuro", () => {
    for (const [hue, palettes] of Object.entries(HOLO_PALETTES)) {
      for (const palette of [palettes.light, palettes.dark]) {
        expect(contrast(palette.fg, palette.bg), `${hue} texto`).toBeGreaterThanOrEqual(7);
        expect(contrast(palette.muted, palette.bg), `${hue} secundario`).toBeGreaterThanOrEqual(4.5);
        expect(contrast(palette.accent, palette.bg), `${hue} acento`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("el tono cambia la paleta, el acento y el orbe; la intensidad llega a <html>", () => {
    const amber = { ...DEFAULT_APPEARANCE, preset: "holo" as const, holo_hue: "ambar" as const, holo_intensity: "alta" as const };
    expect(cssVariables(amber, true)["--color-accent"]).toBe(HOLO_PALETTES.ambar.dark.accent);
    expect(resolvedAccent(amber)).toBe(HOLO_PALETTES.ambar.light.accent);
    // El tono solo afecta al Holograma.
    expect(cssVariables({ ...amber, preset: "oled" }, true)["--color-accent"]).not.toBe(HOLO_PALETTES.ambar.dark.accent);
    applyAppearance(amber);
    expect(document.documentElement.dataset.holoIntensity).toBe("alta");
    applyAppearance(DEFAULT_APPEARANCE);
    expect(document.documentElement.dataset.holoIntensity).toBeUndefined();
  });

  it("franja de estado HUD", async () => {
    expect(linkQuality(null)).toBe("sin enlace");
    expect(linkQuality(40)).toBe("óptimo");
    expect(linkQuality(900)).toBe("lento");
    expect(shortCount(950)).toBe("950");
    expect(shortCount(12345)).toBe("12,3 k");
    const api = { health: () => Promise.resolve({}) } as unknown as ApiClient;
    render(<HudStatus api={api} model={{ provider: "ollama", model: "qwen3:8b" }} usage={{ input: 1200, output: 80 }} busy />);
    expect(screen.getByTestId("hud-status")).toHaveTextContent("procesando");
    expect(screen.getByTestId("hud-status")).toHaveTextContent("qwen3:8b");
    expect(await screen.findByText(/\d+ ms/)).toBeInTheDocument();
  });
});
