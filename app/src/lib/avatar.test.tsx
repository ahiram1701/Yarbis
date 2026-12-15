import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Avatar } from "../components/Avatar";
import { LIVE_STYLES, LiveAvatar, liveStyleOf } from "../components/LiveAvatar";
import { DEFAULT_APPEARANCE, applyAppearance } from "./appearance";
import { orbSvg } from "./orb";

describe("avatar", () => {
  afterEach(() => act(() => applyAppearance(DEFAULT_APPEARANCE)));

  it("el logo del avatar llena la cara: sin su cuadro redondeado de icono", () => {
    const colors = { background: "#0e7490", ink: "#fff" };
    expect(orbSvg(64, colors, { full: true })).toContain('x="0" y="0" width="64" height="64" rx="0"');
    // El icono de la app conserva su cuadro redondeado con margen.
    expect(orbSvg(64, colors)).not.toContain('rx="0"');
  });

  it("reconoce los avatares vivos", () => {
    expect(liveStyleOf("live:ondas")).toBe("ondas");
    expect(liveStyleOf("live:otro")).toBeNull();
    expect(liveStyleOf("🦊")).toBeNull();
  });

  it("cada diseño vivo se dibuja, en grande y en pequeño", () => {
    for (const style of LIVE_STYLES) {
      const { unmount } = render(
        <>
          <LiveAvatar style={style} size={56} />
          <LiveAvatar style={style} size={20} />
        </>,
      );
      const [big, small] = screen.getAllByTestId("live-avatar");
      expect(big).toHaveAttribute("data-live", style);
      expect(big).not.toHaveAttribute("data-small");
      expect(small).toHaveAttribute("data-small", "true");
      unmount();
    }
  });

  it("el avatar vivo pasa por reposo, pensando y hablando", () => {
    act(() => applyAppearance({ ...DEFAULT_APPEARANCE, assistant_avatar: "live:nucleo" }));
    const { rerender } = render(<Avatar size={40} live />);
    expect(screen.getByTestId("live-avatar")).toHaveAttribute("data-state", "idle");
    rerender(<Avatar size={40} live thinking />);
    expect(screen.getByTestId("live-avatar")).toHaveAttribute("data-state", "thinking");
    rerender(<Avatar size={40} live thinking speaking />);
    expect(screen.getByTestId("live-avatar")).toHaveAttribute("data-state", "speaking");
    rerender(<Avatar size={40} live />);
    expect(screen.getByTestId("live-avatar")).toHaveAttribute("data-state", "done");
  });

  it("todas las caras usan el mismo contenedor recortado", () => {
    for (const avatar of ["", "🦊", "live:anillos"]) {
      act(() => applyAppearance({ ...DEFAULT_APPEARANCE, assistant_avatar: avatar }));
      const { container, unmount } = render(<Avatar size={32} />);
      expect(container.querySelector(".avatar-face")).not.toBeNull();
      unmount();
    }
  });
});
