import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Avatar } from "../components/Avatar";
import { BootSequence } from "../components/BootSequence";
import { HoloBackdrop } from "../components/HoloBackdrop";
import { DEFAULT_APPEARANCE, PRESETS, applyAppearance, contrast } from "./appearance";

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
});
