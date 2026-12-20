import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VoiceSection } from "../components/VoiceSection";
import type { ApiClient } from "../api/client";
import type { Settings } from "../api/types";
import { Speaker } from "./voice";
import { WakeListener, lastWakeText, setWakeEnabled, wakeChime } from "./wake";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const wav = new Blob(["x"], { type: "audio/wav" });
type Wake = { heard: boolean; rest: string; text?: string };

function listener(wake: (audio: Blob) => Promise<Wake>) {
  const onWake = vi.fn();
  const mic = { start: vi.fn(async () => {}), stop: vi.fn(async () => true) };
  const l = new WakeListener({ wake }, onWake, vi.fn(), () => mic);
  return { l, onWake };
}

describe("«Oye Yarbis» en el celular", () => {
  it("la frase que llega mientras comprueba otra no se pierde", async () => {
    let first: (v: Wake) => void = () => {};
    const wake = vi
      .fn<(audio: Blob) => Promise<Wake>>()
      .mockImplementationOnce(() => new Promise((r) => (first = r)))
      .mockResolvedValueOnce({ heard: true, rest: "¿Qué hora es?", text: "Yarbis, ¿qué hora es?" });
    const t = listener(wake);
    await t.l.start();
    const checking = t.l.check(wav, 1); // ruido de fondo, viajando a la PC
    await t.l.check(wav, 1.5); // «Yarbis, ¿qué hora es?» mientras tanto
    expect(wake).toHaveBeenCalledTimes(1);
    first({ heard: false, rest: "", text: "mm" });
    await checking;
    expect(wake).toHaveBeenCalledTimes(2);
    expect(t.onWake).toHaveBeenCalledWith("¿Qué hora es?");
    expect(lastWakeText()).toBe("Yarbis, ¿qué hora es?");
  });

  it("el tono usa siempre el mismo contexto de audio, no uno nuevo cada vez", () => {
    const created = vi.fn();
    vi.stubGlobal(
      "AudioContext",
      class {
        constructor() {
          created();
        }
      },
    );
    wakeChime();
    wakeChime();
    expect(created.mock.calls.length).toBeLessThanOrEqual(1);
  });
});

describe("voz bloqueada en iPhone", () => {
  it("guarda las frases y las lee tras el toque", async () => {
    const blocked = Object.assign(new Error("no"), { name: "NotAllowedError" });
    const onBlocked = vi.fn();
    const said: string[] = [];
    const speaker = new Speaker({ engine: "system", onBlocked, onSentence: (t) => t && said.push(t) });
    const speak = vi.spyOn(speaker as unknown as { speakSystem: (t: string) => Promise<void> }, "speakSystem");
    speak.mockRejectedValue(blocked);
    speaker.say("Son las tres.");
    speaker.say("¿Algo más?");
    await speaker.idle();
    expect(onBlocked).toHaveBeenLastCalledWith(true);
    expect(speaker.blocked).toBe(true);
    // Lo que llega despues (respuesta en streaming) se suma, no sustituye.
    speaker.say("Y es jueves.");

    speak.mockResolvedValue(undefined);
    speaker.resume();
    await speaker.idle();
    expect(onBlocked).toHaveBeenLastCalledWith(false);
    expect(said).toEqual(["Son las tres.", "Son las tres.", "¿Algo más?", "Y es jueves."]);
    expect(speaker.blocked).toBe(false);
  });
});

describe("Ajustes → Voz", () => {
  it("muestra lo último que oyó esperando su nombre", async () => {
    const api = { voiceStatus: vi.fn(async () => null), listModels: vi.fn(async () => []) } as unknown as ApiClient;
    const settings = {
      voice: { stt: "local", tts: "local", whisper_model: "base", piper_voice: "", system_voice: "", cloud_provider: "", speed: 1, language: "es", auto_listen: true },
      providers: [],
      default_provider: "",
      appearance: { assistant_name: "Yarbis" },
    } as unknown as Settings;
    setWakeEnabled(true);
    render(<VoiceSection api={api} settings={settings} update={() => {}} />);
    // El primer test dejo lo ultimo oido.
    expect(await screen.findByTestId("wake-heard")).toHaveTextContent("Yarbis, ¿qué hora es?");
    fireEvent.click(screen.getByRole("switch", { name: /Escuchar «Yarbis»/ }));
    expect(screen.queryByTestId("wake-heard")).toBeNull();
    await act(async () => {});
  });
});

describe("burbuja de la PC", () => {
  it("le pasa lo que dijiste tras el nombre una sola vez", async () => {
    const { takeBubbleFirst, mainWindowHidden } = await import("./desktop");
    localStorage.setItem("yarbis.bubble.first", "¿Qué hora es?");
    expect(takeBubbleFirst()).toBe("¿Qué hora es?");
    expect(takeBubbleFirst()).toBe("");
    // Fuera de la app de escritorio nunca hay burbuja.
    expect(await mainWindowHidden()).toBe(false);
  });
});
