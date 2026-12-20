/**
 * Respuesta de la interfaz al enviar y al recibir: sonidos sintetizados con Web Audio
 * (sin archivos) y/o un toque de vibracion.
 *
 * Ajustes → Apariencia → «Respuesta al enviar y recibir» (`ui_feedback`):
 * - "sound": sonido que respeta el modo silencio/vibrar del iPhone (regla de iOS).
 * - "sound_always": suena aunque el iPhone este en vibrar (sesion de audio "playback").
 * - "haptic": solo vibracion. En iPhone (Safari 18+) se consigue alternando un
 *   <input type="checkbox" switch> oculto, que hace vibrar al sistema; en Android, vibrate().
 * - "both": sonido (que respeta el silencio) + vibracion.
 * iOS exige que el audio empiece tras un gesto: el contexto se crea en el primer toque.
 */
import { currentAppearance, type Appearance } from "./appearance";
import { primeAudio } from "./voice";

export type Sound = "send" | "done" | "boot";
export type Feedback = Appearance["ui_feedback"];

let ctx: AudioContext | null = null;

interface AudioSessionNavigator {
  audioSession?: { type: string };
}

// Microfonos abiertos (dictado, modo voz). Con "ambient" o "playback" Safari de iPhone
// rechaza la captura ("AudioSession category is not compatible with audio capture"):
// mientras haya alguno, la sesion vuelve a "auto" (WebKit elige grabar y reproducir por el
// altavoz) y los sonidos no la cambian.
let captures = 0;

function applySession(type: string) {
  const session = (navigator as unknown as AudioSessionNavigator).audioSession;
  if (!session || session.type === type) return;
  try {
    session.type = type;
  } catch {
    // Navegadores sin soporte completo: se queda como este.
  }
}

function setSessionType(mode: Feedback) {
  if (captures > 0) return;
  // "playback" ignora el interruptor de silencio; "ambient" lo respeta (y no corta la musica).
  applySession(mode === "sound_always" ? "playback" : "ambient");
}

/** Antes de pedir el microfono. Cada llamada necesita su `endAudioCapture`. */
export function beginAudioCapture(): void {
  captures++;
  applySession("auto");
}

export function endAudioCapture(): void {
  captures = Math.max(0, captures - 1);
  if (captures === 0) setSessionType(currentAppearance().ui_feedback);
}

function context(mode: Feedback): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  setSessionType(mode);
  ctx ??= new Ctor();
  if (ctx.state === "suspended") void ctx.resume().catch(() => {});
  return ctx;
}

/**
 * El contexto de audio compartido, si puede sonar ya: en la PC (WebView2 deja sonar sin
 * toque) nace funcionando; en iPhone solo tras un toque. Siempre el mismo, nunca uno nuevo.
 */
export function runningContext(): AudioContext | null {
  const audio = ctx ?? context(currentAppearance().ui_feedback);
  return audio?.state === "running" ? audio : null;
}

export function wantsSound(mode: Feedback): boolean {
  return mode === "sound" || mode === "sound_always" || mode === "both";
}

export function wantsHaptic(mode: Feedback): boolean {
  return mode === "haptic" || mode === "both";
}

/** Desbloquea el audio en el primer gesto (necesario en Safari de iPhone). */
export function unlockAudioOnGesture(): () => void {
  const unlock = () => {
    // Siempre: tambien lo usa el tono de «Oye Yarbis» (sin toque no sonaria en iPhone).
    context(currentAppearance().ui_feedback);
    // Y la voz de Yarbis: en cada toque, por si iOS la volvio a bloquear (segundo plano).
    primeAudio();
  };
  window.addEventListener("pointerdown", unlock, { passive: true });
  window.addEventListener("keydown", unlock);
  return () => {
    window.removeEventListener("pointerdown", unlock);
    window.removeEventListener("keydown", unlock);
  };
}

/** Notas de cada sonido: [frecuencia Hz, inicio s, duracion s]. */
const NOTES: Record<Sound, [number, number, number][]> = {
  send: [
    [880, 0, 0.07],
    [1320, 0.05, 0.09],
  ],
  done: [
    [660, 0, 0.1],
    [990, 0.09, 0.14],
  ],
  boot: [
    [220, 0, 0.35],
    [440, 0.18, 0.3],
    [880, 0.42, 0.4],
  ],
};

function playSound(sound: Sound, mode: Feedback) {
  const audio = context(mode);
  if (!audio || audio.state !== "running") return;
  const now = audio.currentTime;
  const master = audio.createGain();
  master.gain.value = 0.06;
  master.connect(audio.destination);
  for (const [freq, start, length] of NOTES[sound]) {
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.type = sound === "boot" ? "triangle" : "sine";
    osc.frequency.setValueAtTime(freq, now + start);
    if (sound === "boot") osc.frequency.exponentialRampToValueAtTime(freq * 1.5, now + start + length);
    gain.gain.setValueAtTime(0, now + start);
    gain.gain.linearRampToValueAtTime(1, now + start + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.001, now + start + length);
    osc.connect(gain).connect(master);
    osc.start(now + start);
    osc.stop(now + start + length + 0.02);
  }
}

let hapticLabel: HTMLLabelElement | null = null;

/** Toque de vibracion: Android con vibrate(); iPhone con el interruptor nativo oculto. */
export function haptic(pattern: number | number[] = 12) {
  if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
    navigator.vibrate(pattern);
    return;
  }
  if (typeof document === "undefined") return;
  if (!hapticLabel) {
    const input = document.createElement("input");
    input.type = "checkbox";
    input.setAttribute("switch", "");
    input.id = "yarbis-haptic";
    hapticLabel = document.createElement("label");
    hapticLabel.htmlFor = input.id;
    hapticLabel.setAttribute("aria-hidden", "true");
    for (const el of [input, hapticLabel]) {
      el.style.cssText = "position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;pointer-events:none";
      el.tabIndex = -1;
    }
    document.body.append(input, hapticLabel);
  }
  hapticLabel.click();
}

/** Respuesta de la interfaz segun el ajuste (`force` la reproduce aunque este apagada). */
export function feedback(sound: Sound, { force, mode = currentAppearance().ui_feedback }: { force?: Feedback; mode?: Feedback } = {}) {
  const effective = force ?? mode;
  if (wantsSound(effective)) playSound(sound, effective);
  if (wantsHaptic(effective) && sound !== "boot") haptic(sound === "done" ? [10, 60, 10] : 12);
}
