import { claimMic } from "./mic-claim";
import { beginAudioCapture, endAudioCapture } from "./sounds";
/**
 * Voz en la app: captar el micro (con deteccion de cuando hablas), convertirlo a WAV
 * para el motor, y leer en voz alta la respuesta frase a frase mientras llega.
 */

export const SAMPLE_RATE = 16_000;

// ------------------------------------------------------------------ texto

/** Quita el Markdown y lo que no tiene sentido leer en voz alta. */
export function cleanForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?(```|$)/g, " ") // bloques de codigo (tambien sin cerrar)
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\s*\[(\d+)\]/g, "") // citas [1]
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/^\s*\d+\.\s+/gm, "")
    .replace(/^\s*>\s?/gm, "")
    .replace(/^\s*\|.*\|\s*$/gm, " ") // tablas
    .replace(/(\*\*|__|\*|_|~~)(.+?)\1/g, "$2")
    .replace(/https?:\/\/\S+/g, "el enlace")
    .replace(/\s+/g, " ")
    .trim();
}

const SENTENCE_END = /([.!?¡¿…;:]+["»”')\]]*\s+|\n\s*\n|\n(?=\s*[-*\d#>]))/g;

/**
 * Corta el texto que va llegando en frases completas. Devuelve las frases listas
 * y lo que queda pendiente (una frase a medias). Con `final` lo devuelve todo.
 */
export function splitSentences(
  buffer: string,
  final = false,
  minChars = 24,
  /** Aun no se ha dicho nada: vale cortar en una coma para empezar a hablar antes. */
  eager = false,
): { ready: string[]; rest: string } {
  const ready: string[] = [];
  let start = 0;
  let pending = "";
  for (const match of buffer.matchAll(SENTENCE_END)) {
    const end = (match.index ?? 0) + match[0].length;
    pending += buffer.slice(start, end);
    start = end;
    // Frases muy cortas ("Vale.") se juntan con la siguiente: suena mas natural.
    if (cleanForSpeech(pending).length >= minChars) {
      ready.push(pending);
      pending = "";
    }
  }
  let rest = pending + buffer.slice(start);
  if (eager && !ready.length && !final) {
    const comma = /[,—–]\s+/g;
    let cut = -1;
    for (const m of rest.matchAll(comma)) {
      const end = (m.index ?? 0) + m[0].length;
      if (cleanForSpeech(rest.slice(0, end)).length >= 40) {
        cut = end;
        break;
      }
    }
    if (cut > 0) {
      ready.push(rest.slice(0, cut));
      rest = rest.slice(cut);
    }
  }
  if (final && rest.trim()) {
    ready.push(rest);
    rest = "";
  }
  return { ready: ready.map(cleanForSpeech).filter(Boolean), rest };
}

/**
 * La frase parece a medias (acaba en "y", "pero", "este...", una coma): seguramente
 * solo estas pensando y vas a seguir hablando.
 */
export function looksUnfinished(text: string): boolean {
  const t = text
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  if (!t) return false;
  if (/(,|\.\.\.|…|-)$/.test(t)) return true;
  const last = t.replace(/[^a-z\s]/g, " ").trim().split(/\s+/).pop() ?? "";
  return ["y", "o", "e", "u", "pero", "que", "porque", "entonces", "este", "eh", "em", "mm", "ehh", "osea", "pues", "como", "de", "del", "la", "el", "los", "las", "un", "una", "con", "para", "por", "en", "a", "si", "cuando", "donde", "mi", "tu"].includes(last);
}

/** "Si", "vale", "adelante"... -> true; "no", "cancela"... -> false; otra cosa -> null. */
export function yesOrNo(text: string): boolean | null {
  const t = text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z ]/g, " ")
    .trim()
    // «Yarbis, sí» / «oye, no»: el nombre o una muletilla delante no cuentan.
    .replace(/^((yarbis|jarvis|yarvis|oye|eh|pues|este)\s+)+/, "");
  if (/^(no|nop|nel|cancela|cancelar|deniega|denegar|para|detente|mejor no)\b/.test(t)) return false;
  if (/^(si|sip|simon|vale|ok|okay|claro|adelante|hazlo|dale|permitir|permite|de acuerdo|va|sale|correcto)\b/.test(t)) return true;
  return null;
}

function words(text: string): string[] {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9ñ ]/g, " ")
    .split(/\s+/)
    .filter(Boolean);
}

/** Cuantas palabras de `a` aparecen en `b` en el mismo orden (subsecuencia comun mas larga). */
function orderedOverlap(a: string[], b: string[]): number {
  let prev = new Array<number>(b.length + 1).fill(0);
  for (const word of a) {
    const row = [0];
    for (let j = 0; j < b.length; j++) row.push(word === b[j] ? prev[j] + 1 : Math.max(prev[j + 1], row[j]));
    prev = row;
  }
  return prev[b.length];
}

/**
 * ¿Lo que se oyo es el eco de lo que acaba de decir Yarbis por el altavoz? (Sin cascos,
 * el micro de la PC lo recoge.) Se compara con cada frase dicha y en orden: el eco repite
 * la frase; tu respuesta solo comparte algunas palabras («Abre la calculadora» no es el
 * eco de «La calculadora está abierta»). Una frase corta tiene que coincidir entera.
 */
export function isEcho(heard: string, spoken: string[], minOverlap = 0.6): boolean {
  const said = words(heard);
  if (said.length < 2) return false; // «sí», «no», «para»: respuestas, no eco
  const needed = said.length <= 4 ? said.length : Math.ceil(said.length * minOverlap);
  return spoken.some((sentence) => orderedOverlap(said, words(sentence)) >= needed);
}

export function micError(e: unknown): string {
  const name = e instanceof Error ? e.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") return "No hay permiso para usar el micrófono. Actívalo en la configuración de privacidad.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No encuentro ningún micrófono conectado.";
  if (name === "NotReadableError") return "Otra aplicación está usando el micrófono.";
  return e instanceof Error ? e.message : String(e);
}

// ------------------------------------------------------------------- audio

/**
 * Remuestrea a `rate` Hz. Al bajar (48 kHz -> 16 kHz) promedia cada ventana: sin ese
 * filtro, las frecuencias altas se "doblan" (aliasing) y Whisper entiende peor.
 */
export function resample(input: Float32Array, fromRate: number, rate = SAMPLE_RATE): Float32Array {
  if (fromRate === rate) return input;
  const length = Math.max(0, Math.floor((input.length * rate) / fromRate));
  const out = new Float32Array(length);
  const step = fromRate / rate;
  if (step > 1) {
    for (let i = 0; i < length; i++) {
      const from = i * step;
      const to = Math.min(input.length, from + step);
      let sum = 0;
      let weight = 0;
      for (let k = Math.floor(from); k < Math.ceil(to); k++) {
        const w = Math.min(k + 1, to) - Math.max(k, from); // parte de la muestra dentro de la ventana
        sum += input[k] * w;
        weight += w;
      }
      out[i] = weight ? sum / weight : 0;
    }
    return out;
  }
  for (let i = 0; i < length; i++) {
    const pos = i * step;
    const left = Math.floor(pos);
    const right = Math.min(left + 1, input.length - 1);
    const frac = pos - left;
    out[i] = input[left] * (1 - frac) + input[right] * frac;
  }
  return out;
}

/** Float32 mono -> WAV PCM 16 bits. */
export function encodeWav(samples: Float32Array, rate = SAMPLE_RATE): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const text = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  };
  text(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export function rms(frame: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < frame.length; i++) sum += frame[i] * frame[i];
  return Math.sqrt(sum / (frame.length || 1));
}

/**
 * Detector de voz por energia con suelo de ruido adaptativo. Se le pasan trozos de
 * audio (~20-100 ms) y avisa cuando empiezas a hablar y cuando terminas.
 */
export class SpeechDetector {
  noise = 0.004;
  speaking = false;
  /** Multiplica el umbral (algo mas alto mientras Yarbis habla, para no oirse a si mismo). */
  sensitivity = 1;
  /** Mientras Yarbis habla no aprende el "ruido": aprenderia su propio eco y dejaria de oirte. */
  freezeNoise = false;
  private voiced = 0;
  private silence = 0;
  private talked = 0;
  private held = false;

  private readonly opts: { startMs: number; endMs: number; minLevel: number; holdMs: number };

  constructor(opts: Partial<SpeechDetector["opts"]> = {}) {
    this.opts = { startMs: 160, endMs: 1200, minLevel: 0.012, holdMs: 600, ...opts };
  }

  /**
   * Devuelve "start", "hold" (llevas `holdMs` hablando: no era una tos), "end" o null.
   */
  push(level: number, ms: number): "start" | "hold" | "end" | null {
    const threshold = Math.max(this.opts.minLevel, this.noise * 3) * this.sensitivity;
    const loud = level > threshold;
    if (!this.speaking) {
      if (!loud && !this.freezeNoise) this.noise = this.noise * 0.95 + level * 0.05; // aprende el ruido de fondo
      this.voiced = loud ? this.voiced + ms : Math.max(0, this.voiced - ms);
      if (this.voiced >= this.opts.startMs) {
        this.speaking = true;
        this.silence = 0;
        this.talked = this.voiced;
        this.held = false;
        return "start";
      }
      return null;
    }
    if (loud) this.talked += ms;
    if (!this.held && this.talked >= this.opts.holdMs) {
      this.held = true;
      return "hold";
    }
    this.silence = loud ? 0 : this.silence + ms;
    if (this.silence >= this.opts.endMs) {
      this.speaking = false;
      this.voiced = 0;
      return "end";
    }
    return null;
  }

  reset() {
    this.speaking = false;
    this.voiced = 0;
    this.silence = 0;
    this.talked = 0;
    this.held = false;
  }
}

export interface MicEvents {
  /** Nivel 0..1 aproximado, para animar. */
  onLevel?: (level: number) => void;
  onSpeechStart?: () => void;
  /** Sigues hablando tras ~0,6 s: es voz de verdad (para interrumpir sin esperar). */
  onSpeechHold?: () => void;
  /** Lo que dijiste, en WAV de 16 kHz. */
  onUtterance?: (wav: Blob, seconds: number) => void;
  /** El sistema cerro el micro (pantalla bloqueada, otra app lo cogio...). */
  onEnded?: () => void;
}

/** El micro abierto: detecta frases (modo voz) o graba hasta `stop` (dictado). */
export class Mic {
  readonly detector: SpeechDetector;
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private node: ScriptProcessorNode | null = null;
  private chunks: Float32Array[] = [];
  private preroll: Float32Array[] = [];
  private recording = false;
  paused = false;
  private capturing = false;
  private unclaim: (() => void) | null = null;

  constructor(
    private readonly events: MicEvents = {},
    private readonly mode: "vad" | "manual" = "vad",
    detector: ConstructorParameters<typeof SpeechDetector>[0] = {},
    // background: la escucha de «Oye Yarbis» (no aparta a nadie del micro).
    private readonly opts: { background?: boolean } = {},
  ) {
    this.detector = new SpeechDetector(detector);
  }

  async start(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Este navegador no deja usar el micrófono (hace falta HTTPS).");
    if (!this.capturing) {
      this.capturing = true;
      if (!this.opts.background) this.unclaim = claimMic();
      beginAudioCapture();
    }
    try {
      await this.open();
    } catch (e) {
      // Falle donde falle (permiso, AudioContext...): micro apagado y sesion de audio devuelta.
      await this.stop();
      throw e;
    }
  }

  private async open(): Promise<void> {
    await this.closeGraph(); // si se reabre tras cerrarlo el sistema, fuera lo anterior
    this.chunks = [];
    this.preroll = [];
    this.recording = false;
    this.detector.reset();
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    for (const track of this.stream.getAudioTracks()) track.onended = () => this.events.onEnded?.();
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    this.ctx = new Ctx();
    await this.ctx.resume();
    const source = this.ctx.createMediaStreamSource(this.stream);
    // ScriptProcessor: obsoleto pero universal, y no necesita cargar un modulo (CSP).
    this.node = this.ctx.createScriptProcessor(2048, 1, 1);
    const rate = this.ctx.sampleRate;
    const frameMs = (2048 / rate) * 1000;
    this.node.onaudioprocess = (e) => {
      const frame = new Float32Array(e.inputBuffer.getChannelData(0));
      const level = rms(frame);
      this.events.onLevel?.(Math.min(1, level * 12));
      if (this.mode === "manual") {
        if (!this.paused) this.chunks.push(frame);
        return;
      }
      if (this.paused) return;
      const change = this.detector.push(level, frameMs);
      if (!this.recording) {
        this.preroll.push(frame);
        if (this.preroll.length > Math.ceil(400 / frameMs)) this.preroll.shift(); // 0,4 s antes del inicio
      } else {
        this.chunks.push(frame);
      }
      if (change === "start") {
        this.recording = true;
        this.chunks = [...this.preroll];
        this.preroll = [];
        this.events.onSpeechStart?.();
      } else if (change === "hold") {
        this.events.onSpeechHold?.();
      } else if (change === "end") {
        this.recording = false;
        this.emit(rate);
      } else if (this.recording && this.chunks.length * frameMs > 30_000) {
        this.recording = false; // como mucho 30 s por frase
        this.detector.reset();
        this.emit(rate);
      }
    };
    source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  /** El micro sigue abierto y recibiendo audio. */
  get live(): boolean {
    return !!this.stream?.getAudioTracks().some((t) => t.readyState === "live") && this.ctx?.state !== "closed";
  }

  private emit(rate: number): boolean {
    const total = this.chunks.reduce((n, c) => n + c.length, 0);
    const all = new Float32Array(total);
    let offset = 0;
    for (const c of this.chunks) {
      all.set(c, offset);
      offset += c.length;
    }
    this.chunks = [];
    if (total / rate < 0.35) return false; // un golpe, no una frase
    this.events.onUtterance?.(encodeWav(resample(all, rate)), total / rate);
    return true;
  }

  /** Deja de escuchar y, en modo manual, entrega lo grabado (true si habia algo). */
  async stop(): Promise<boolean> {
    const emitted = this.mode === "manual" && this.ctx ? this.emit(this.ctx.sampleRate) : false;
    await this.closeGraph();
    this.chunks = [];
    this.preroll = [];
    this.recording = false;
    this.detector.reset();
    this.release();
    return emitted;
  }

  /** Desconecta el procesador, para las pistas y cierra el contexto de audio. */
  private async closeGraph(): Promise<void> {
    if (this.node) {
      this.node.onaudioprocess = null;
      this.node.disconnect();
    }
    this.stream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    const ctx = this.ctx;
    this.node = null;
    this.stream = null;
    this.ctx = null;
    await ctx?.close().catch(() => undefined);
  }

  private release() {
    if (!this.capturing) return;
    this.capturing = false;
    this.unclaim?.();
    this.unclaim = null;
    endAudioCapture();
  }
}

// ---------------------------------------------------------------- hablar

export interface SpeakerOptions {
  engine: "system" | "local" | "cloud";
  /** Audio de una frase (motor local o nube). */
  fetchAudio?: (text: string) => Promise<Blob>;
  systemVoice?: string;
  speed?: number;
  language?: string;
  onSpeaking?: (speaking: boolean) => void;
  /** La frase que empieza a sonar (subtitulos); "" al callarse. */
  onSentence?: (text: string) => void;
  /** El navegador no deja sonar sin un toque (true) o ya se puede (false). */
  onBlocked?: (blocked: boolean) => void;
}

// Un solo <audio> para todas las respuestas. Safari (iPhone) solo deja sonar un audio
// que se empezo a reproducir tras un toque: `primeAudio` se llama en ese toque (abrir el
// modo voz) y luego se reutiliza el mismo elemento cambiandole el `src`.
let sharedAudio: HTMLAudioElement | null = null;
const SILENCE = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=";

function audioElement(): HTMLAudioElement {
  sharedAudio ??= new Audio();
  return sharedAudio;
}

// ¿Ya sono algo tras un toque? Sin eso, en iPhone Yarbis contesta pero no se le oye.
let unlocked = false;
const unlockListeners = new Set<() => void>();

export function audioUnlocked(): boolean {
  return unlocked;
}

export function onAudioUnlocked(fn: () => void): () => void {
  unlockListeners.add(fn);
  return () => unlockListeners.delete(fn);
}

/** Llamar dentro de un toque/clic: desbloquea el audio (y la voz del sistema) en iPhone. */
export function primeAudio(): void {
  if (typeof window === "undefined") return;
  const audio = audioElement();
  // Ya desbloqueado y sonando una respuesta: no tocarlo (cortaria la frase).
  if (!audio.paused && !audio.ended) return;
  audio.src = SILENCE;
  // Promise.resolve: algun navegador (y jsdom) no devuelve promesa.
  void Promise.resolve(audio.play())
    .then(() => {
      if (unlocked) return;
      unlocked = true;
      unlockListeners.forEach((fn) => fn());
    })
    .catch(() => undefined);
  if (typeof speechSynthesis !== "undefined") {
    const warm = new SpeechSynthesisUtterance("");
    warm.volume = 0;
    speechSynthesis.speak(warm);
  }
}

export function systemVoices(): SpeechSynthesisVoice[] {
  return typeof speechSynthesis === "undefined" ? [] : speechSynthesis.getVoices();
}

let decoder: AudioContext | null = null;

/** Volumen (0..1) cada 50 ms de un audio; sin pasar el audio por WebAudio al sonar (iPhone). */
async function envelopeOf(blob: Blob): Promise<number[]> {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return [];
    decoder ??= new Ctx();
    const buffer = await decoder.decodeAudioData(await blob.arrayBuffer());
    const data = buffer.getChannelData(0);
    const step = Math.max(1, Math.floor(buffer.sampleRate / 20));
    const out: number[] = [];
    for (let i = 0; i < data.length; i += step) out.push(Math.min(1, rms(data.subarray(i, i + step)) * 5));
    return out;
  } catch {
    return [];
  }
}

/** Cola de frases que se leen en orden; `stop` lo corta todo (interrupcion). */
export class Speaker {
  private queue: string[] = [];
  private playing = false;
  private generation = 0;
  private audio: HTMLAudioElement | null = null;
  private ducked = false;
  private prefetch = new Map<string, Promise<Blob>>();
  private idleWaiters: (() => void)[] = [];
  // Volumen de la frase que suena, en trozos de 50 ms (para animar el orbe).
  private envelope: number[] = [];
  // Frases que el navegador no dejo sonar (iPhone sin un toque): esperan a `resume`.
  private held: string[] = [];

  constructor(public opts: SpeakerOptions) {}

  /** ¿Hay frases esperando a que toques la pantalla para poder sonar? */
  get blocked(): boolean {
    return this.held.length > 0;
  }

  /** Tras un toque (y `primeAudio`): lee lo que no pudo sonar. */
  resume() {
    if (!this.held.length) return;
    this.queue = [...this.held, ...this.queue];
    this.held = [];
    this.opts.onBlocked?.(false);
    if (!this.playing) void this.loop(this.generation);
  }

  /** Cambia voz, velocidad... desde la siguiente frase. */
  setOptions(patch: Partial<SpeakerOptions>) {
    this.opts = { ...this.opts, ...patch };
    this.prefetch.clear(); // el audio ya pedido seria con la voz anterior
  }

  /** Nivel 0..1 de la voz de Yarbis ahora mismo. */
  level(): number {
    if (!this.playing || this.ducked) return 0;
    const audio = this.audio;
    if (audio && this.envelope.length) return this.envelope[Math.floor(audio.currentTime * 20)] ?? 0;
    // Voz del sistema: no hay audio que medir, un pulso de habla.
    const t = performance.now() / 1000;
    return 0.35 + 0.25 * Math.abs(Math.sin(t * 7)) * Math.abs(Math.sin(t * 2.3));
  }

  get busy(): boolean {
    return this.playing || this.queue.length > 0;
  }

  say(sentence: string) {
    const text = sentence.trim();
    if (!text) return;
    if (this.held.length) {
      // Sigue bloqueado: espera con las demas al toque (no arranca otra vuelta).
      this.held.push(text);
      return;
    }
    this.queue.push(text);
    if (this.opts.engine !== "system" && this.opts.fetchAudio && !this.prefetch.has(text)) {
      this.prefetch.set(text, this.opts.fetchAudio(text)); // pide el audio mientras suena el anterior
    }
    if (!this.playing) void this.loop(this.generation);
  }

  /** Espera a que termine de hablar. */
  idle(): Promise<void> {
    if (!this.busy) return Promise.resolve();
    return new Promise((resolve) => this.idleWaiters.push(resolve));
  }

  stop() {
    this.generation++;
    this.queue = [];
    if (this.held.length) {
      this.held = [];
      this.opts.onBlocked?.(false);
    }
    this.prefetch.clear();
    this.duck(false);
    if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
    if (this.audio) {
      this.audio.pause();
      this.audio.onended?.(new Event("ended"));
      this.audio = null;
    }
    this.finish();
  }

  /**
   * Bajar la voz mientras compruebo si me estas hablando (una tos no debe cortar la
   * respuesta). `duck(false)` la devuelve a su volumen.
   */
  duck(on: boolean) {
    if (this.ducked === on) return;
    this.ducked = on;
    if (this.audio) this.audio.volume = on ? 0.25 : 1;
    if (typeof speechSynthesis !== "undefined" && speechSynthesis.speaking) {
      if (on) speechSynthesis.pause();
      else speechSynthesis.resume();
    }
  }

  private finish() {
    if (this.playing) {
      this.playing = false;
      this.opts.onSentence?.("");
      this.opts.onSpeaking?.(false);
    }
    const waiters = this.idleWaiters;
    this.idleWaiters = [];
    waiters.forEach((w) => w());
  }

  private async loop(generation: number) {
    this.playing = true;
    this.opts.onSpeaking?.(true);
    while (this.queue.length && generation === this.generation) {
      const text = this.queue.shift()!;
      this.opts.onSentence?.(text);
      try {
        if (this.opts.engine === "system" || !this.opts.fetchAudio) await this.speakSystem(text);
        else await this.playAudio(text, generation);
      } catch (error) {
        if (error instanceof Error && error.name === "NotAllowedError") {
          // iPhone: sin un toque previo no deja sonar nada (tampoco la voz del sistema).
          // Se guardan las frases y se pide un toque.
          if (generation === this.generation) {
            this.held = [...this.held, text, ...this.queue];
            this.queue = [];
            this.opts.onBlocked?.(true);
          }
          break;
        }
        // El motor de voz fallo (modelo sin descargar, nube caida...): mejor la voz del
        // sistema que quedarse callado.
        console.warn("No se pudo leer en voz alta:", error);
        if (generation === this.generation) await this.speakSystem(text).catch(() => undefined);
      }
    }
    if (generation === this.generation) this.finish();
  }

  private speakSystem(text: string): Promise<void> {
    return new Promise((resolve, reject) => {
      if (typeof speechSynthesis === "undefined") return resolve();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = this.opts.language || "es-ES";
      utterance.rate = this.opts.speed ?? 1;
      const voice = systemVoices().find((v) => v.name === this.opts.systemVoice);
      if (voice) utterance.voice = voice;
      utterance.onend = () => resolve();
      utterance.onerror = (e) => {
        // Sin un toque previo (iPhone): lo mismo que un <audio> bloqueado.
        if (e.error === "not-allowed") reject(Object.assign(new Error("not-allowed"), { name: "NotAllowedError" }));
        else resolve();
      };
      speechSynthesis.speak(utterance);
    });
  }

  private async playAudio(text: string, generation: number): Promise<void> {
    const pending = this.prefetch.get(text) ?? this.opts.fetchAudio!(text);
    this.prefetch.delete(text);
    const blob = await pending;
    if (generation !== this.generation) return;
    this.envelope = await envelopeOf(blob);
    if (generation !== this.generation) return;
    const audio = audioElement();
    const url = URL.createObjectURL(blob);
    audio.src = url;
    audio.playbackRate = 1;
    audio.volume = this.ducked ? 0.25 : 1;
    this.audio = audio;
    try {
      await new Promise<void>((resolve, reject) => {
        audio.onended = () => resolve();
        audio.onerror = () => reject(new Error("audio no valido"));
        audio.play().catch(reject);
      });
    } finally {
      audio.onended = null;
      audio.onerror = null;
      URL.revokeObjectURL(url);
      if (this.audio === audio) this.audio = null;
    }
  }
}
