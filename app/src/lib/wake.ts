/**
 * «Oye Yarbis»: el micro abierto esperando su nombre. Cada frase corta se manda al motor
 * (`/api/voice/wake`), que la transcribe en tu equipo y dice si empieza por el nombre.
 * Nada sale del equipo: el motor solo acepta esto con la voz local.
 */
import { ApiError } from "../api/client";
import { Mic, type MicEvents } from "./voice";

/** Frases mas largas no son "Yarbis, ...": no merece la pena transcribirlas. */
export const WAKE_MAX_SECONDS = 8;
const KEY = "yarbis.wake";

export interface WakeApi {
  wake: (audio: Blob) => Promise<{ heard: boolean; rest: string }>;
}

type MicLike = Pick<Mic, "start" | "stop">;

export class WakeListener {
  private mic: MicLike | null = null;
  private checking = false;
  private running = false;

  constructor(
    private readonly api: WakeApi,
    private readonly onWake: (rest: string) => void,
    private readonly onError: (message: string) => void,
    // Fin de frase antes que en el modo voz: "Yarbis" es corto y se quiere respuesta ya.
    private readonly makeMic: (events: MicEvents) => MicLike = (events) => new Mic(events, "vad", { endMs: 700 }, { background: true }),
  ) {}

  get active(): boolean {
    return this.running;
  }

  async start(): Promise<void> {
    if (this.running) return;
    this.running = true;
    const mic = this.makeMic({
      onUtterance: (wav, seconds) => void this.check(wav, seconds),
      onEnded: () => {
        // El sistema cerro el micro (otra app, pantalla bloqueada): se reintenta luego.
        void this.stop().then(() => this.onError("El micrófono se cerró."));
      },
    });
    this.mic = mic;
    try {
      await mic.start();
    } catch (e) {
      this.mic = null;
      this.running = false;
      throw e;
    }
  }

  /** Suelta el micro (lo usa el modo voz, el dictado o la camara). */
  async stop(): Promise<void> {
    this.running = false;
    const mic = this.mic;
    this.mic = null;
    await mic?.stop();
  }

  /** Para las pruebas: lo que haria el micro al terminar una frase. */
  async check(wav: Blob, seconds: number): Promise<void> {
    // Mientras se comprueba una frase, las que llegan se descartan: nada de cola.
    if (!this.running || this.checking || seconds > WAKE_MAX_SECONDS) return;
    this.checking = true;
    try {
      const result = await this.api.wake(wav);
      if (result.heard && this.running) this.onWake(result.rest);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        await this.stop();
        this.onError(e.message);
      }
      // Otros fallos (motor reiniciandose...): se sigue escuchando.
    } finally {
      this.checking = false;
    }
  }
}

/** ¿Escuchar su nombre en este dispositivo? (cada uno decide: la PC y el celular). */
export function wakeEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setWakeEnabled(on: boolean): void {
  try {
    if (on) localStorage.setItem(KEY, "1");
    else localStorage.removeItem(KEY);
  } catch {
    /* almacenamiento bloqueado */
  }
  window.dispatchEvent(new Event("yarbis:wake"));
}

/** Un tono corto de "te escucho" (no depende de los sonidos de la interfaz). */
export function wakeChime(): void {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    const now = ctx.currentTime;
    const master = ctx.createGain();
    master.gain.value = 0.08;
    master.connect(ctx.destination);
    for (const [freq, start] of [
      [784, 0],
      [1175, 0.09],
    ] as const) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0, now + start);
      gain.gain.linearRampToValueAtTime(1, now + start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.001, now + start + 0.18);
      osc.connect(gain).connect(master);
      osc.start(now + start);
      osc.stop(now + start + 0.2);
    }
    setTimeout(() => void ctx.close().catch(() => undefined), 600);
  } catch {
    /* sin audio */
  }
}
