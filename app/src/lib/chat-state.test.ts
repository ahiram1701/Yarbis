import { describe, expect, it } from "vitest";
import { parseBlock, parseSse } from "../api/sse";
import type { RunEvent } from "../api/types";
import { addUserMessage, applyEvent, dropLastTurn, emptyChat, fromMessages } from "./chat-state";

const base = { run_id: "r", conversation_id: "c" };

function run(events: Partial<RunEvent>[]) {
  return events.reduce((state, e) => applyEvent(state, { ...base, ...e } as RunEvent), emptyChat);
}

describe("chat-state", () => {
  it("acumula deltas y herramientas en un solo mensaje", () => {
    const state = run([
      { type: "run.started" },
      { type: "thinking.delta", text: "pienso" },
      { type: "text.delta", text: "Hola " },
      { type: "tool.call.started", call_id: "t1", name: "read_file", input: { path: "a" } },
      { type: "tool.call.finished", call_id: "t1", name: "read_file", output: "contenido", is_error: false },
      { type: "text.delta", text: "mundo" },
    ]);
    expect(state.runId).toBe("r");
    expect(state.items).toHaveLength(1);
    const item = state.items[0];
    if (item?.kind !== "assistant") throw new Error("esperaba asistente");
    expect(item.text).toBe("Hola mundo");
    expect(item.thinking).toBe("pienso");
    expect(item.tools[0]).toMatchObject({ name: "read_file", status: "done", output: "contenido" });
  });

  it("el texto del turno siguiente va tras la tarjeta de herramienta", () => {
    const state = run([
      { type: "run.started" },
      {
        type: "message.completed",
        message: { role: "assistant", content: [{ type: "tool_use", id: "t1", name: "write_file", input: {} }] },
      },
      { type: "tool.call.started", call_id: "t1", name: "write_file", input: {} },
      { type: "tool.call.finished", call_id: "t1", name: "write_file", output: "ok", is_error: false },
      { type: "text.delta", text: "Hecho" },
    ]);
    expect(state.items.map((i) => (i.kind === "assistant" ? [i.tools.length, i.text] : i.kind))).toEqual([
      [1, ""],
      [0, "Hecho"],
    ]);
  });

  it("agrupa los eventos de cada subagente", () => {
    const sub = (agent_id: string, event: Record<string, unknown>) => ({ type: "subagent.event", agent_id, event });
    const state = run([
      { type: "run.started" },
      sub("explorer-1", { type: "subagent.started", agent_type: "explorer", task: "busca" }),
      sub("explorer-1", { type: "tool.call.started", name: "grep" }),
      sub("explorer-1", { type: "text.delta", text: "encontrado" }),
      sub("explorer-1", { type: "subagent.finished" }),
    ] as Partial<RunEvent>[]);
    const item = state.items[0];
    if (item?.kind !== "assistant") throw new Error("esperaba asistente");
    expect(item.agents).toEqual([
      { id: "explorer-1", type: "explorer", task: "busca", text: "encontrado", tools: ["grep"], status: "done" },
    ]);
  });

  it("gestiona permisos y el fin de la ejecucion", () => {
    let state = run([
      { type: "run.started" },
      { type: "permission.requested", request_id: "p1", call_id: "t", tool: "shell", risk: "execute", input: {}, reason: "" },
    ]);
    expect(state.permissions).toHaveLength(1);
    state = applyEvent(state, { ...base, type: "permission.resolved", request_id: "p1", allowed: true, remember: false } as RunEvent);
    expect(state.permissions).toHaveLength(0);
    state = applyEvent(state, { ...base, type: "run.failed", error: "boom" } as RunEvent);
    expect(state.runId).toBeNull();
    expect(state.items.at(-1)).toMatchObject({ kind: "notice", tone: "error", text: "boom" });
  });

  it("reconstruye el historial con resultados de herramientas", () => {
    const items = fromMessages([
      { role: "user", content: [{ type: "text", text: "lee a" }] },
      { role: "assistant", content: [{ type: "tool_use", id: "t1", name: "read_file", input: { path: "a" } }] },
      { role: "user", content: [{ type: "tool_result", tool_use_id: "t1", content: "x", is_error: true }] },
      { role: "assistant", content: [{ type: "text", text: "hecho" }] },
    ]);
    expect(items.map((i) => i.kind)).toEqual(["user", "assistant", "assistant"]);
    const tool = items[1]?.kind === "assistant" ? items[1].tools[0] : undefined;
    expect(tool).toMatchObject({ status: "error", output: "x" });
  });
});

describe("adjuntos", () => {
  it("reconstruye documentos e imagenes de los mensajes del usuario", () => {
    const [item] = fromMessages([
      {
        role: "user",
        content: [
          { type: "document", attachment_id: "a1", name: "informe.pdf", media_type: "application/pdf", text: "...", truncated: false },
          { type: "image", media_type: "image/png", data: "AAAA", name: "foto.png" },
          { type: "text", text: "mira" },
        ],
      },
    ]);
    expect(item).toMatchObject({
      kind: "user",
      text: "mira",
      attachments: [
        { name: "informe.pdf", mediaType: "application/pdf" },
        { name: "foto.png", mediaType: "image/png", image: "data:image/png;base64,AAAA" },
      ],
    });
  });
});

describe("sse", () => {
  it("parsea bloques con id, evento y comentarios", () => {
    expect(parseBlock(": keepalive")).toBeNull();
    expect(parseBlock('id: 3\nevent: text.delta\ndata: {"a":1}')).toEqual({ id: 3, event: "text.delta", data: '{"a":1}' });
  });

  it("une trozos de red partidos", async () => {
    const chunks = ["id: 1\nevent: a\nda", "ta: x\n\n: ping\n\nid: 2\nev", "ent: b\ndata: y\n\n"];
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const c of chunks) controller.enqueue(new TextEncoder().encode(c));
        controller.close();
      },
    });
    const out = [];
    for await (const m of parseSse(stream)) out.push(m);
    expect(out).toEqual([
      { id: 1, event: "a", data: "x" },
      { id: 2, event: "b", data: "y" },
    ]);
  });
});

describe("dropLastTurn", () => {
  it("quita la respuesta tras el ultimo mensaje del usuario y lo conserva", () => {
    let state = addUserMessage(emptyChat, "uno");
    state = { ...state, items: [...state.items, { kind: "notice", key: "n1", tone: "info", text: "r1" }] };
    state = addUserMessage(state, "dos");
    state = { ...state, items: [...state.items, { kind: "notice", key: "n2", tone: "error", text: "fallo" }] };
    const dropped = dropLastTurn(state);
    expect(dropped.items.map((i) => (i.kind === "user" ? i.text : i.kind))).toEqual(["uno", "notice", "dos"]);
  });

  it("no cambia nada si no hay mensajes del usuario", () => {
    expect(dropLastTurn(emptyChat)).toBe(emptyChat);
  });
});
