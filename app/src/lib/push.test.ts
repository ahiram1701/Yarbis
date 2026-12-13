import { afterEach, describe, expect, it, vi } from "vitest";
import { onPushOpen, pushState } from "./push";

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("avisos push", () => {
  it("en iPhone pide añadir la app a la pantalla de inicio antes", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X)");
    expect(await pushState()).toBe("install-first");
    vi.restoreAllMocks();
  });

  it("sin soporte de push no se muestra nada", async () => {
    expect(await pushState()).toBe("unsupported");
  });

  it("tocar un aviso con la app cerrada abre su conversacion (?c=) y limpia la URL", () => {
    window.history.replaceState(null, "", "/?c=conv-1");
    const open = vi.fn();
    const off = onPushOpen(open);
    expect(open).toHaveBeenCalledWith("conv-1");
    expect(window.location.search).toBe("");
    off();
  });
});
