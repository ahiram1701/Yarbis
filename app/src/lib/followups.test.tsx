import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MessageView } from "../components/MessageView";
import { isSilentAnswer, parseTrigger, presets, repeatLabel, toLocalInput, whenLabel } from "./followups";

const NOW = new Date(2026, 11, 17, 10, 30); // jueves 17 dic, 10:30 local

describe("seguimientos", () => {
  it("reconoce el mensaje disparador del motor", () => {
    const text = "[Seguimiento #7 · revisar] el envio del paquete\n\n(Seguimiento automatico: el usuario no esta escribiendo ahora. Revisa esto.)";
    expect(parseTrigger(text)).toEqual({ id: 7, label: "revisar", instruction: "el envio del paquete" });
    expect(parseTrigger("[Seguimiento #3 · recordar] como le fue")).toEqual({ id: 3, label: "recordar", instruction: "como le fue" });
    expect(parseTrigger("hola [Seguimiento #1 · x] y")).toBeNull();
  });

  it("oculta la respuesta sin novedades, tambien a medio llegar", () => {
    expect(isSilentAnswer("[[SIN NOVEDADES]]")).toBe(true);
    expect(isSilentAnswer(" [[SIN NOVEDADES]]. ")).toBe(true);
    expect(isSilentAnswer("[[SIN NOV")).toBe(true);
    expect(isSilentAnswer("Hay novedades: [[SIN NOVEDADES]]")).toBe(false);
    expect(isSilentAnswer("[[otra cosa]]")).toBe(false);
  });

  it("describe cuando y cada cuanto", () => {
    expect(whenLabel(new Date(2026, 11, 17, 18, 0), NOW)).toMatch(/^hoy 18:00/);
    expect(whenLabel(new Date(2026, 11, 18, 9, 0), NOW)).toMatch(/^mañana 9:00/);
    expect(whenLabel(new Date(2026, 11, 21, 9, 0), NOW)).toMatch(/lun.*21.*dic.*9:00/);
    expect(repeatLabel({ repeat_minutes: 1440, until_done: true, until_at: null })).toBe("cada día · hasta lograrlo");
    expect(repeatLabel({ repeat_minutes: 120, until_done: false, until_at: null })).toBe("cada 2 h");
    expect(repeatLabel({ repeat_minutes: null, until_done: false, until_at: null })).toBe("");
  });

  it("atajos de tiempo", () => {
    const list = presets(NOW);
    expect(list.map((p) => p.label)).toEqual(["En 1 hora", "Esta tarde", "Mañana 9:00", "El lunes 9:00"]);
    expect(toLocalInput(list[2]!.at)).toBe("2026-12-18T09:00");
    expect(toLocalInput(list[3]!.at)).toBe("2026-12-21T09:00");
    expect(presets(new Date(2026, 11, 17, 19, 0)).map((p) => p.label)).not.toContain("Esta tarde");
  });

  it("el disparador se pinta como marca y la revision sin novedades no se ve", () => {
    const { rerender, container } = render(
      <MessageView item={{ kind: "user", key: "u", text: "[Seguimiento #2 · recordar] la entrevista" }} />,
    );
    expect(screen.getByTestId("followup-marker").textContent).toContain("recordar: la entrevista");
    expect(screen.queryByTestId("user-message")).toBeNull();
    rerender(<MessageView item={{ kind: "assistant", key: "a", text: "[[SIN NOVEDADES]]", thinking: "", tools: [], streaming: false }} />);
    expect(container.textContent).toBe("");
  });
});

describe("modo proactivo", () => {
  it("ya no se elige a mano y un chat que lo tenia se ve como «Preguntar»", async () => {
    const { MODES, chatMode } = await import("../api/types");
    expect(MODES.map((m) => m.value)).not.toContain("proactive");
    expect(chatMode("proactive")).toBe("ask");
    expect(chatMode("auto")).toBe("auto");
    expect(MODES.map((m) => m.value)).toContain("full");
    expect(chatMode("full")).toBe("full");
  });
});

describe("modo «Todo permitido»", () => {
  it("avisa en Ajustes solo cuando está elegido", async () => {
    const { PermissionsSection } = await import("../components/PermissionsSection");
    type Props = Parameters<typeof PermissionsSection>[0];
    const settings = (mode: string) => ({ permissions: { mode, allow: [], ask: [], deny: [] } }) as unknown as Props["settings"];
    const { rerender } = render(<PermissionsSection settings={settings("auto")} update={() => {}} />);
    expect(screen.queryByTestId("full-mode-warning")).toBeNull();
    rerender(<PermissionsSection settings={settings("full")} update={() => {}} />);
    expect(screen.getByTestId("full-mode-warning").textContent).toContain("sin preguntar");
    expect(screen.getByRole("radio", { name: /Todo permitido/ }).getAttribute("aria-checked")).toBe("true");
  });
});
