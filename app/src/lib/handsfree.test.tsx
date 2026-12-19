import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { PermissionRequested } from "../api/types";
import { PermissionCard } from "../components/PermissionCard";
import { claimMic, micBusy } from "./mic-claim";
import type { MicEvents } from "./voice";
import { WakeListener, setWakeEnabled, wakeEnabled } from "./wake";

afterEach(cleanup);

const wav = new Blob(["x"], { type: "audio/wav" });

function listener(wake: (audio: Blob) => Promise<{ heard: boolean; rest: string }>) {
  const onWake = vi.fn();
  const onError = vi.fn();
  const mic = { start: vi.fn(async () => {}), stop: vi.fn(async () => true) };
  let events: MicEvents = {};
  const l = new WakeListener({ wake }, onWake, onError, (e) => {
    events = e;
    return mic;
  });
  return { l, onWake, onError, mic, events: () => events };
}

describe("«Oye Yarbis»", () => {
  it("solo despierta cuando el motor oye su nombre, y con lo que dijiste después", async () => {
    const answers = [
      { heard: false, rest: "" },
      { heard: true, rest: "¿Qué hora es?" },
    ];
    const t = listener(async () => answers.shift()!);
    await t.l.start();
    expect(t.mic.start).toHaveBeenCalled();
    await t.l.check(wav, 1.2);
    expect(t.onWake).not.toHaveBeenCalled();
    await t.l.check(wav, 2);
    expect(t.onWake).toHaveBeenCalledWith("¿Qué hora es?");
  });

  it("no transcribe frases largas, ni varias a la vez, ni en pausa", async () => {
    let resolve: (v: { heard: boolean; rest: string }) => void = () => {};
    const wake = vi.fn(() => new Promise<{ heard: boolean; rest: string }>((r) => (resolve = r)));
    const t = listener(wake);
    await t.l.start();
    await t.l.check(wav, 12);
    expect(wake).not.toHaveBeenCalled();
    const first = t.l.check(wav, 1);
    await t.l.check(wav, 1); // llega mientras se comprueba la anterior: fuera
    expect(wake).toHaveBeenCalledTimes(1);
    resolve({ heard: true, rest: "" });
    await first;
    expect(t.onWake).toHaveBeenCalledTimes(1);

    await t.l.stop();
    expect(t.mic.stop).toHaveBeenCalled();
    await t.l.check(wav, 1);
    expect(wake).toHaveBeenCalledTimes(1);
  });

  it("sin voz local se detiene y lo explica", async () => {
    const t = listener(async () => {
      throw new ApiError(409, "Escuchar tu nombre necesita la voz local");
    });
    await t.l.start();
    await t.l.check(wav, 1);
    expect(t.onError).toHaveBeenCalledWith("Escuchar tu nombre necesita la voz local");
    expect(t.l.active).toBe(false);
  });

  it("se activa por dispositivo y se aparta cuando otro usa el micro", () => {
    setWakeEnabled(true);
    expect(wakeEnabled()).toBe(true);
    setWakeEnabled(false);
    expect(wakeEnabled()).toBe(false);
    const release = claimMic();
    expect(micBusy()).toBe(true);
    release();
    release(); // dos veces no descuenta de mas
    expect(micBusy()).toBe(false);
  });
});

describe("eco y respuestas por voz", () => {
  it("reconoce su propia voz devuelta por el altavoz", async () => {
    const { isEcho, yesOrNo } = await import("./voice");
    const said = ["La calculadora está abierta delante de ti.", "Y luego dejé un 1 en pantalla."];
    expect(isEcho("Y luego dejé un 1 en pantalla.", said)).toBe(true);
    expect(isEcho("y luego deje un uno en pantalla", said)).toBe(true);
    expect(isEcho("Abre el bloc de notas", said)).toBe(false);
    expect(isEcho("Abre la calculadora", said)).toBe(false); // mismo tema, no eco
    const asked = ["¿Te dejo usar el ratón y el teclado durante media hora? Di sí o no.", "No te entiendo: pulsa Permitir o Denegar en la pantalla."];
    expect(isEcho("Di sí o no", asked)).toBe(true);
    expect(isEcho("No te entiendo, pulsa permitir o denegar", asked)).toBe(true);
    expect(isEcho("Sí, hazlo", asked)).toBe(false);
    expect(isEcho("Sí", said)).toBe(false); // respuestas cortas nunca son eco
    expect(isEcho("Hola qué tal", [])).toBe(false);
    expect(yesOrNo("Yarbis, sí, hazlo")).toBe(true);
    expect(yesOrNo("Oye no")).toBe(false);
    expect(yesOrNo("¡Garriz!")).toBeNull();
  });
});

describe("permiso para controlar el equipo", () => {
  const request = (extra: Partial<PermissionRequested> = {}): PermissionRequested => ({
    type: "permission.requested",
    run_id: "r",
    request_id: "q",
    call_id: "c",
    tool: "computer_click",
    input: { x: 1, y: 2 },
    risk: "critical",
    reason: "modo ask: riesgo critical",
    remember_rule: null,
    task_grant: "computer",
    ...extra,
  });

  it("ofrece permitirlo para toda la tarea", () => {
    const onDecide = vi.fn();
    render(<PermissionCard request={request()} onDecide={onDecide} />);
    fireEvent.click(screen.getByRole("button", { name: "Permitir 30 min" }));
    expect(onDecide).toHaveBeenLastCalledWith(true, true);
    cleanup();
    render(<PermissionCard request={request()} onDecide={onDecide} />);
    fireEvent.click(screen.getByRole("button", { name: "Solo esta vez" }));
    expect(onDecide).toHaveBeenLastCalledWith(true, false);
    expect(screen.queryByRole("button", { name: "Permitir siempre" })).toBeNull();
  });

  it("lo demás sigue igual", () => {
    render(<PermissionCard request={request({ tool: "shell", risk: "execute", task_grant: null, remember_rule: "shell(ls)", input: { command: "ls" } })} onDecide={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Permitir" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Permitir siempre" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Permitir 30 min" })).toBeNull();
  });
});

describe("modo voz compacto (manos libres)", () => {
  it("es una pastilla flotante que se puede abrir o terminar", async () => {
    const { VoiceMode } = await import("../components/VoiceMode");
    const api = {
      getSettings: vi.fn(async () => ({ settings: { voice: { tts: "system", system_voice: "", speed: 1, language: "es", auto_listen: true } } })),
      voicePrepare: vi.fn(async () => ({ stt_ready: true, tts_ready: true, download: { state: "ready", progress: 1, what: "" } })),
    } as unknown as import("../api/client").ApiClient;
    const chat = { state: { items: [], permissions: [] }, busy: false, running: false, error: null } as unknown as Parameters<typeof VoiceMode>[0]["chat"];
    const onExpand = vi.fn();
    const onClose = vi.fn();
    render(<VoiceMode api={api} chat={chat} assistantName="Yarbis" variant="compact" onExpand={onExpand} onClose={onClose} />);
    const pill = screen.getByTestId("voice-compact");
    expect(pill).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Modo voz" })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Abrir el modo voz" })[0]!);
    expect(onExpand).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Terminar" }));
    expect(onClose).toHaveBeenCalled();
    // Sin micro (jsdom) lo explica en la propia pastilla.
    expect(await screen.findByText("No puedo usar la voz")).toBeInTheDocument();
  });
});
