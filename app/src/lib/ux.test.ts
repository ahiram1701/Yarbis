import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { summarizeInput } from "../components/PermissionCard";
import { validRule } from "../components/PermissionsSection";
import { DEFAULT_APPEARANCE, accentContrast, applyAppearance, cssVariables } from "./appearance";
import { startPresence } from "./presence";
import { dismissToast, onToasts, toast, type Toast } from "./toast";

describe("toasts", () => {
  it("apila, no repite el mismo texto y se cierran", () => {
    let seen: Toast[] = [];
    const off = onToasts((t) => (seen = t));
    const a = toast("Hola", { ms: 0 });
    toast("Hola", { ms: 0 });
    toast.error(new Error("Fallo"));
    expect(seen.map((t) => t.text)).toEqual(["Hola", "Fallo"]);
    expect(seen[1]?.kind).toBe("error");
    dismissToast(a + 1);
    for (const t of seen) dismissToast(t.id);
    expect(seen).toEqual([]);
    off();
  });
});

describe("personalizacion", () => {
  afterEach(() => localStorage.clear());

  it("las esquinas cambian los radios de Tailwind", () => {
    expect(cssVariables({ ...DEFAULT_APPEARANCE, corners: "square" }, false)["--radius-xl"]).toBe("0.25rem");
    expect(cssVariables({ ...DEFAULT_APPEARANCE, corners: "round" }, false)["--radius-xl"]).toBe("1.125rem");
    expect(cssVariables(DEFAULT_APPEARANCE, false)["--radius-md"]).toBe("0.375rem");
  });

  it("estilo de mensajes y fondo van como atributos de <html>", () => {
    applyAppearance({ message_style: "document", chat_background: "dots" }, { persist: false });
    expect(document.documentElement.dataset.messages).toBe("document");
    expect(document.documentElement.dataset.chatBg).toBe("dots");
  });

  it("avisa de un acento que apenas se ve sobre el fondo", () => {
    expect(accentContrast(DEFAULT_APPEARANCE)).toBeGreaterThanOrEqual(3);
    expect(accentContrast({ ...DEFAULT_APPEARANCE, theme: "light", accent: "#fde047" })).toBeLessThan(3);
  });
});

describe("permisos", () => {
  it("resume el comando, la ruta o la URL", () => {
    expect(summarizeInput({ command: "git status", cwd: "." })).toEqual({ label: "Comando", value: "git status" });
    expect(summarizeInput({ content: "x", path: "a.txt" })).toEqual({ label: "Ruta", value: "a.txt" });
    expect(summarizeInput({ n: 1 })).toBeNull();
  });

  it("valida las reglas con la sintaxis del motor", () => {
    expect(validRule("shell(git status*)")).toBe(true);
    expect(validRule("web_search")).toBe(true);
    expect(validRule("write_file(docs/[*].md)")).toBe(true);
    expect(validRule("dos palabras")).toBe(false);
    expect(validRule("shell(a)\nshell(b)")).toBe(false);
  });
});

describe("presencia", () => {
  it("avisa al motor de la conversacion abierta y al salir", () => {
    vi.spyOn(document, "hasFocus").mockReturnValue(true);
    const presence = vi.fn(() => Promise.resolve());
    const handle = startPresence({ presence } as unknown as ApiClient, null);
    handle.setConversation("c1");
    handle.setConversation("c1"); // sin cambios: no repite
    handle.stop();
    expect(presence.mock.calls.map((c) => [(c as unknown[])[1], (c as unknown[])[2]])).toEqual([
      [null, true],
      ["c1", true],
      [null, false],
    ]);
    vi.restoreAllMocks();
  });
});
