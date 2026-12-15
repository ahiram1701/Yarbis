/**
 * Sonidos de interfaz sintetizados con Web Audio (sin archivos): suaves y cortos.
 * Solo suenan con Ajustes → Apariencia → «Sonidos de interfaz». iOS exige que el audio
 * empiece tras un gesto: el contexto se crea (o se reanuda) en el primer toque o tecla.
 */
import { currentAppearance } from "./appearance";

export type Sound = "send" | "done" | "boot";

let ctx: AudioContext | null = null;

function context(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  ctx ??= new Ctor();
  if (ctx.state === "suspended") void ctx.resume().catch(() => {});
  return ctx;
}

/** Desbloquea el audio en el primer gesto (necesario en Safari de iPhone). */
export function unlockAudioOnGesture(): () => void {
  const unlock = () => {
    if (currentAppearance().ui_sounds) context();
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

export function play(sound: Sound, { force = false } = {}) {
  if (!force && !currentAppearance().ui_sounds) return;
  const audio = context();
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
