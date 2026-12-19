/**
 * Quien usa el micro en primer plano (modo voz, dictado). La escucha de «Oye Yarbis» se
 * aparta mientras tanto y vuelve al terminar: en el iPhone dos capturas a la vez fallan.
 */
let holders = 0;
const EVENT = "yarbis:mic";

export function claimMic(): () => void {
  holders++;
  window.dispatchEvent(new Event(EVENT));
  let released = false;
  return () => {
    if (released) return;
    released = true;
    holders--;
    window.dispatchEvent(new Event(EVENT));
  };
}

export function micBusy(): boolean {
  return holders > 0;
}

export function onMicClaims(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}
