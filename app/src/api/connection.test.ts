import { afterEach, describe, expect, it } from "vitest";
import { forgetConnection, isPaired, resolveConnection } from "./connection";

function visit(url: string) {
  window.history.replaceState(null, "", url);
}

describe("resolveConnection", () => {
  afterEach(() => {
    forgetConnection();
    visit("/");
  });

  it("empareja por el fragmento (mismo origen) y lo recuerda", async () => {
    visit("/#token=abc");
    const conn = await resolveConnection();
    expect(conn).toEqual({ baseUrl: window.location.origin, token: "abc" });
    expect(window.location.hash).toBe(""); // el token no se queda en la barra
    expect(isPaired()).toBe(true);
    sessionStorage.clear(); // la PWA reabierta: sesion nueva
    expect(await resolveConnection()).toEqual(conn);
  });

  it("un motor de otro origen (desarrollo) solo dura la sesion", async () => {
    visit("/?engine=http://127.0.0.1:9999&token=dev");
    expect(await resolveConnection()).toEqual({ baseUrl: "http://127.0.0.1:9999", token: "dev" });
    expect(isPaired()).toBe(false);
  });

  it("olvidar el emparejado pide escanear de nuevo", async () => {
    visit("/#token=abc");
    await resolveConnection();
    forgetConnection();
    await expect(resolveConnection()).rejects.toThrow();
  });
});
