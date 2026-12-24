import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Message, RunEvent } from "../api/types";
import { QueuedMessages } from "../components/QueuedMessages";
import { applyEvent, emptyChat, fromMessages } from "./chat-state";
import { loadDraft, saveDraft } from "./drafts";

const run = (events: object[]) => events.reduce((s: typeof emptyChat, e) => applyEvent(s, { run_id: "r", ...e } as RunEvent), emptyChat);
const user = (text: string): Message => ({ role: "user", content: [{ type: "text", text }] });
const queued = (id: string, text: string) => ({ type: "message.queued", queued_id: id, message: user(text) });

describe("mensajes en espera", () => {
  it("esperan fuera de la conversacion y entran en su sitio al entregarse", () => {
    let state = run([{ type: "run.started" }, { type: "text.delta", text: "miro" }, queued("q", "en rojo"), queued("q", "en rojo")]);
    expect(state.queue.map((q) => q.text)).toEqual(["en rojo"]);
    expect(state.items).toHaveLength(1);
    state = [
      { type: "message.completed", message: { role: "assistant", content: [{ type: "text", text: "miro" }] } },
      { type: "message.delivered", queued_id: "q", message: user("en rojo") },
      { type: "text.delta", text: "vale" },
    ].reduce((s, e) => applyEvent(s, { run_id: "r", ...e } as RunEvent), state);
    expect(state.queue).toEqual([]);
    expect(state.items.map((i) => i.kind !== "notice" && [i.kind, i.text])).toEqual([["assistant", "miro"], ["user", "en rojo"], ["assistant", "vale"]]);
  });

  it("al detener se vacia la cola y las herramientas dejan de girar", () => {
    const state = run([
      { type: "run.started" },
      { type: "tool.call.started", call_id: "t", name: "shell", input: {} },
      queued("a", "uno"),
      { type: "message.unqueued", queued_id: "a", reason: "returned" },
      queued("b", "dos"),
      { type: "run.cancelled" },
    ]);
    expect(state.queue).toEqual([]);
    const item = state.items[0];
    expect(item?.kind === "assistant" && item.tools[0]?.status).toBe("error");
  });

  it("una herramienta sin resultado guardado se ve interrumpida", () => {
    const [item] = fromMessages([{ role: "assistant", content: [{ type: "tool_use", id: "t", name: "shell", input: {} }] }]);
    expect(item?.kind === "assistant" && item.tools[0]).toMatchObject({ status: "error", isError: true });
  });

  it("se pueden quitar o enviar ya, y avisa si falta un permiso", () => {
    const remove = vi.fn();
    const now = vi.fn();
    const items = [{ id: "a", text: "uno", attachments: [] }];
    const { rerender } = render(<QueuedMessages items={items} waitingPermission={false} onRemove={remove} onSendNow={now} />);
    fireEvent.click(screen.getByRole("button", { name: "Quitar mensaje: uno" }));
    fireEvent.click(screen.getByRole("button", { name: /Enviar ya/ }));
    expect(remove).toHaveBeenCalledWith("a");
    expect(now).toHaveBeenCalledOnce();
    rerender(<QueuedMessages items={items} waitingPermission onRemove={remove} onSendNow={now} />);
    expect(screen.getByRole("status").textContent).toContain("respondas al permiso");
  });
});

describe("borradores", () => {
  beforeEach(() => sessionStorage.clear());
  it("cada conversacion guarda el suyo", () => {
    saveDraft("a", "hola");
    saveDraft("b", "otra");
    saveDraft("b", " ");
    expect([loadDraft("a"), loadDraft("b")]).toEqual(["hola", ""]);
    expect(sessionStorage).toHaveLength(1);
  });
});
