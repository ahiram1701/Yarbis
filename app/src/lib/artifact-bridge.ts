/**
 * Lado de Yarbis del puente con las apps (artefactos): atiende `window.yarbis` del iframe.
 *
 * Solo se aceptan mensajes del iframe del artefacto abierto (`event.source`), y cada
 * operacion va a un manejador concreto: el iframe nunca ve el token ni la API.
 */

export interface BridgeHandlers {
  get: (key: string) => Promise<unknown>;
  set: (key: string, value: unknown) => Promise<void>;
  delete: (key: string) => Promise<void>;
  keys: () => Promise<string[]>;
  ask: (prompt: string, system?: string) => Promise<string>;
}

interface BridgeCall {
  yarbisCall: number;
  op: keyof BridgeHandlers;
  args: { key?: unknown; value?: unknown; prompt?: unknown; system?: unknown };
}

const OPS = new Set<keyof BridgeHandlers>(["get", "set", "delete", "keys", "ask"]);

function isCall(data: unknown): data is BridgeCall {
  if (typeof data !== "object" || data === null) return false;
  const d = data as Partial<BridgeCall>;
  return typeof d.yarbisCall === "number" && typeof d.op === "string" && OPS.has(d.op) && typeof d.args === "object";
}

async function run(handlers: BridgeHandlers, call: BridgeCall): Promise<unknown> {
  const { args } = call;
  const key = typeof args.key === "string" ? args.key.slice(0, 200) : "";
  switch (call.op) {
    case "get":
      return handlers.get(key);
    case "set":
      return handlers.set(key, args.value);
    case "delete":
      return handlers.delete(key);
    case "keys":
      return handlers.keys();
    case "ask":
      return handlers.ask(String(args.prompt ?? ""), typeof args.system === "string" ? args.system : undefined);
  }
}

/** Escucha las llamadas del iframe que devuelva `frame()`. Devuelve la funcion para dejar de escuchar. */
export function connectBridge(frame: () => HTMLIFrameElement | null, handlers: BridgeHandlers, target: Window = window): () => void {
  const onMessage = (event: MessageEvent) => {
    const source = frame()?.contentWindow;
    if (!source || event.source !== source || !isCall(event.data)) return;
    const id = event.data.yarbisCall;
    run(handlers, event.data).then(
      (value) => source.postMessage({ yarbisReply: id, value: value ?? null }, "*"),
      (error: unknown) => source.postMessage({ yarbisReply: id, error: error instanceof Error ? error.message : String(error) }, "*"),
    );
  };
  target.addEventListener("message", onMessage);
  return () => target.removeEventListener("message", onMessage);
}
