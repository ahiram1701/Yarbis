import { describe, expect, it, vi } from "vitest";
import { officeFormats } from "../components/ArtifactPanel";
import { connectBridge, type BridgeHandlers } from "./artifact-bridge";
import { requiredModules } from "./react-runtime";

function handlers(): BridgeHandlers {
  return {
    get: vi.fn(async (key: string) => ({ key })),
    set: vi.fn(async () => {}),
    delete: vi.fn(async () => {}),
    keys: vi.fn(async () => ["a"]),
    ask: vi.fn(async (prompt: string) => `eco: ${prompt}`),
  };
}

function setup(h: BridgeHandlers) {
  const target = new EventTarget() as unknown as Window;
  const replies: unknown[] = [];
  const frameWindow = { postMessage: (msg: unknown) => replies.push(msg) } as unknown as Window;
  const frame = { contentWindow: frameWindow } as HTMLIFrameElement;
  const off = connectBridge(() => frame, h, target);
  const send = (data: unknown, source: unknown = frameWindow) =>
    target.dispatchEvent(Object.assign(new Event("message"), { data, source }));
  return { replies, send, off };
}

describe("puente de artefactos", () => {
  it("atiende las llamadas del iframe y responde con el mismo id", async () => {
    const h = handlers();
    const { replies, send } = setup(h);
    send({ yarbisCall: 1, op: "ask", args: { prompt: "hola" } });
    send({ yarbisCall: 2, op: "set", args: { key: "k", value: [1] } });
    await vi.waitFor(() => expect(replies).toHaveLength(2));
    expect(replies).toContainEqual({ yarbisReply: 1, value: "eco: hola" });
    expect(replies).toContainEqual({ yarbisReply: 2, value: null });
    expect(h.set).toHaveBeenCalledWith("k", [1]);
  });

  it("ignora mensajes de otras ventanas y operaciones desconocidas", async () => {
    const h = handlers();
    const { replies, send } = setup(h);
    send({ yarbisCall: 1, op: "get", args: { key: "x" } }, {} as Window);
    send({ yarbisCall: 2, op: "fetch", args: {} });
    await new Promise((r) => setTimeout(r, 10));
    expect(replies).toHaveLength(0);
    expect(h.get).not.toHaveBeenCalled();
  });

  it("devuelve los errores como mensaje", async () => {
    const h = { ...handlers(), ask: async () => Promise.reject(new Error("sin permiso")) };
    const { replies, send } = setup(h);
    send({ yarbisCall: 7, op: "ask", args: { prompt: "x" } });
    await vi.waitFor(() => expect(replies).toEqual([{ yarbisReply: 7, error: "sin permiso" }]));
  });
});

describe("ayudas de artefactos", () => {
  it("detecta las librerias que importa un componente", () => {
    expect(requiredModules('var a=require("react");var b=require(\'recharts\');require("react")')).toEqual(["react", "recharts"]);
  });

  it("ofrece Word y Excel solo cuando tienen sentido", () => {
    expect(officeFormats("markdown", "# Hola")).toEqual(["docx"]);
    expect(officeFormats("markdown", "| a | b |\n|---|---|\n| 1 | 2 |")).toEqual(["docx", "xlsx"]);
    expect(officeFormats("code:csv", "a,b")).toEqual(["xlsx"]);
    expect(officeFormats("html", "<table>")).toEqual([]);
  });
});
