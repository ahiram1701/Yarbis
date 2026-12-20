import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { Settings } from "../api/types";

// Micro de mentira: el test "dice" frases llamando a onUtterance.
const mics: { events: { onUtterance?: (wav: Blob, seconds: number) => void }; stop: () => Promise<boolean> }[] = [];
vi.mock("./voice", async (original) => {
  const real = await original<typeof import("./voice")>();
  class FakeMic {
    detector = { sensitivity: 1, freezeNoise: false, speaking: false };
    paused = false;
    constructor(readonly events: { onUtterance?: (wav: Blob, seconds: number) => void }) {
      mics.push(this);
    }
    start = vi.fn(async () => {});
    stop = vi.fn(async () => true);
  }
  return { ...real, Mic: FakeMic };
});

afterEach(() => {
  cleanup();
  mics.length = 0;
});

const wav = new Blob(["x"], { type: "audio/wav" });
const say = async (seconds = 2) => {
  await act(async () => mics.at(-1)!.events.onUtterance!(wav, seconds));
};

describe("solo hacerme caso a mí", () => {
  it("el modo voz ignora otra voz y no manda nada", async () => {
    const { VoiceMode } = await import("../components/VoiceMode");
    const transcribe = vi.fn(async () => ({ text: "", other_voice: true }));
    const api = {
      getSettings: vi.fn(async () => ({ settings: { voice: { tts: "system", system_voice: "", speed: 1, language: "es", auto_listen: true } } })),
      voicePrepare: vi.fn(async () => ({ stt_ready: true, tts_ready: true, download: { state: "ready", progress: 1, what: "" } })),
      transcribe,
    } as unknown as ApiClient;
    const send = vi.fn(async () => true);
    const chat = { state: { items: [], permissions: [] }, busy: false, running: false, error: null, send } as unknown as Parameters<typeof VoiceMode>[0]["chat"];
    render(<VoiceMode api={api} chat={chat} assistantName="Yarbis" variant="compact" onExpand={vi.fn()} onClose={vi.fn()} />);
    await waitFor(() => expect(mics.length).toBe(1));
    await say();
    await waitFor(() => expect(transcribe).toHaveBeenCalled());
    // Pide comprobar la voz (cuarto argumento) y, siendo otra persona, no manda nada.
    expect(transcribe.mock.calls[0]).toHaveLength(4);
    expect((transcribe.mock.calls[0] as unknown[])[3]).toBe(true);
    await act(async () => {});
    expect(send).not.toHaveBeenCalled();
  });

  it("grabar mi voz: tres frases y se enciende el filtro", async () => {
    const { VoiceSection } = await import("../components/VoiceSection");
    let samples = 0;
    const status = () => ({ stt_ready: true, tts_ready: true, local_installed: true, download: { state: "ready", progress: 1, what: "" }, speaker_available: true, speaker_samples: samples });
    const voiceEnroll = vi.fn(async () => {
      samples += 1;
      return status();
    });
    const api = {
      voiceStatus: vi.fn(async () => status()),
      voiceEnroll,
      voiceForget: vi.fn(async () => ((samples = 0), status())),
      listModels: vi.fn(async () => []),
    } as unknown as ApiClient;
    const update = vi.fn();
    const settings = {
      voice: { stt: "local", tts: "local", whisper_model: "base", piper_voice: "", system_voice: "", cloud_provider: "", speed: 1, language: "es", auto_listen: true, only_my_voice: false },
      providers: [],
      default_provider: "",
      appearance: { assistant_name: "Yarbis" },
    } as unknown as Settings;
    render(<VoiceSection api={api} settings={settings} update={update} />);
    expect(await screen.findByRole("switch", { name: "Solo hacerme caso a mí" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: /Grabar mi voz/ }));
    expect(await screen.findByText(/Frase 1 de 3/)).toBeInTheDocument();
    await say(0.6); // demasiado corta: no se guarda
    expect(voiceEnroll).not.toHaveBeenCalled();
    expect(screen.getByText("Di la frase completa.")).toBeInTheDocument();
    await say();
    expect(await screen.findByText(/Frase 2 de 3/)).toBeInTheDocument();
    await say();
    await say();
    await waitFor(() => expect(voiceEnroll).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(screen.queryByTestId("my-voice-recording")).toBeNull());
    expect(update).toHaveBeenCalledWith({ voice: expect.objectContaining({ only_my_voice: true }) });
    expect(mics[0]!.stop).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Borrar mi voz/ })).toBeInTheDocument();
  });
});
