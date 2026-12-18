import { afterEach, describe, expect, it, vi } from "vitest";
import { beginAudioCapture, endAudioCapture, feedback } from "./sounds";

describe("sesion de audio en iPhone", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("deja grabar mientras hay un microfono abierto y despues vuelve a ambient", () => {
    const session = { type: "ambient" };
    vi.stubGlobal("navigator", { audioSession: session });
    // Nodo falso: cualquier metodo existe y devuelve el propio nodo (connect encadenado).
    // Es una funcion para que tambien sirva como metodo (osc.frequency.setValueAtTime(...)).
    const node = (): unknown =>
      new Proxy(() => node(), { get: (_t, key) => (key === "then" ? undefined : node()), set: () => true });
    vi.stubGlobal(
      "AudioContext",
      class {
        state = "running";
        currentTime = 0;
        destination = node();
        resume = () => Promise.resolve();
        createOscillator = node;
        createGain = node;
        createBiquadFilter = node;
        createDynamicsCompressor = node;
      },
    );

    beginAudioCapture();
    expect(session.type).toBe("auto");
    // Un sonido de la interfaz no puede volver a "ambient" con el microfono abierto (rompe la captura).
    feedback("done", { mode: "sound" });
    expect(session.type).toBe("auto");
    beginAudioCapture(); // dictado y modo voz a la vez
    endAudioCapture();
    expect(session.type).toBe("auto");
    endAudioCapture();
    expect(session.type).toBe("ambient");
  });
});
