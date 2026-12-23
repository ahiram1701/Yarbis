import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

const SOURCE = readFileSync(resolve(process.cwd(), "public/sw.js"), "utf-8");
const ORIGIN = "https://pc.tail1.ts.net:8444";

/** Ejecuta sw.js con una cache y una red falsas; devuelve lo que responderia a una peticion. */
function worker(network: () => Promise<Response>, cached: Record<string, string>) {
  const listeners: Record<string, (event: unknown) => void> = {};
  const put = vi.fn();
  const caches = {
    match: async (request: string | { url: string }) => {
      const path = typeof request === "string" ? request : new URL(request.url).pathname;
      return path in cached ? new Response(cached[path]) : undefined;
    },
    open: async () => ({ put }),
  };
  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type: string, listener: (event: unknown) => void) => (listeners[type] = listener),
  };
  new Function("self", "caches", "fetch", SOURCE)(self, caches, network);
  const get = (path: string, mode = "navigate") => {
    let answer: Promise<Response> | undefined;
    listeners.fetch({
      request: { url: ORIGIN + path, method: "GET", mode },
      respondWith: (response: Promise<Response>) => (answer = response),
    });
    return answer;
  };
  return { get, put };
}

describe("service worker", () => {
  it.each([502, 503, 504])("con un %i de Tailscale abre la interfaz guardada, no una pagina en blanco", async (status) => {
    const { get, put } = worker(async () => new Response("", { status }), { "/": "interfaz", "/assets/a.js": "codigo" });
    expect(await (await get("/"))!.text()).toBe("interfaz");
    expect(await (await get("/?c=1"))!.text()).toBe("interfaz");
    expect(await (await get("/assets/a.js", "cors"))!.text()).toBe("codigo");
    expect(put).not.toHaveBeenCalled();
  });

  it("sin nada guardado devuelve la respuesta original", async () => {
    const { get } = worker(async () => new Response("", { status: 502 }), {});
    expect((await get("/"))!.status).toBe(502);
  });

  it("sin red tambien abre la interfaz guardada", async () => {
    const { get } = worker(() => Promise.reject(new TypeError("sin red")), { "/": "interfaz" });
    expect(await (await get("/"))!.text()).toBe("interfaz");
  });

  it("con el motor en marcha usa la version actual; un 404 y la API no se tocan", async () => {
    const ok = worker(async () => new Response("nueva"), { "/": "vieja" });
    expect(await (await ok.get("/"))!.text()).toBe("nueva");
    expect(ok.put).toHaveBeenCalled();
    expect(ok.get("/api/health", "cors")).toBeUndefined();
    const missing = worker(async () => new Response("", { status: 404 }), { "/": "interfaz" });
    expect((await missing.get("/no-existe"))!.status).toBe(404);
  });
});
