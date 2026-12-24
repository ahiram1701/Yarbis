import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { RunEvent } from "../api/types";
import { MessageView } from "../components/MessageView";
import { applyEvent, emptyChat, type ChatItem } from "./chat-state";

describe("ramificar y conversaciones largas", () => {
  it("se puede continuar en otra conversacion desde una respuesta terminada", () => {
    const fork = vi.fn();
    const item: ChatItem = { kind: "assistant", key: "a", text: "hola", thinking: "", tools: [], streaming: false };
    const { rerender } = render(<MessageView item={item} onFork={fork} />);
    fireEvent.click(screen.getByRole("button", { name: "Continuar en otra conversación" }));
    expect(fork).toHaveBeenCalledOnce();
    rerender(<MessageView item={{ ...item, streaming: true }} onFork={fork} />);
    expect(screen.queryByRole("button", { name: "Continuar en otra conversación" })).toBeNull();
  });

  it("el aviso de resumen es uno solo, que cambia al terminar", () => {
    const step = (s: typeof emptyChat, status: string) => applyEvent(s, { run_id: "r", type: "context.compacted", status } as RunEvent);
    const during = step(emptyChat, "started");
    expect(during.items).toMatchObject([{ kind: "notice", text: expect.stringContaining("Resumiendo") }]);
    expect(step(during, "done").items).toMatchObject([{ kind: "notice", text: expect.stringContaining("resumen de lo anterior") }]);
    expect(step(during, "failed").items).toHaveLength(1);
  });
});
