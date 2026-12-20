import { Ear, EarOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { ApiClient } from "../api/client";
import { useAppearance } from "../hooks/useAppearance";
import { useChat } from "../hooks/useChat";
import { micBusy, onMicClaims } from "../lib/mic-claim";
import { touchDevice } from "../lib/camera";
import { mainWindowHidden, onVoiceBubbleClosed, showVoiceBubble } from "../lib/desktop";
import { audioUnlocked, micError, onAudioUnlocked, primeAudio } from "../lib/voice";
import { WakeListener, setWakeEnabled, wakeChime, wakeEnabled } from "../lib/wake";
import { VoiceMode } from "./VoiceMode";

/** Tras responder, cuanto espera a que sigas sin decir su nombre. */
export const FOLLOW_UP_MS = 8000;
const CONVERSATION_KEY = "yarbis.handsfree";

// "silent": escucha, pero en el iPhone aun no puede sonar (falta un toque).
export type WakeStatus = "off" | "listening" | "silent" | "talking" | "needs-tap" | "error";

// Estado compartido con el indicador de la barra lateral.
let status: { state: WakeStatus; message: string } = { state: "off", message: "" };
const listeners = new Set<() => void>();
function setStatus(state: WakeStatus, message = "") {
  if (status.state === state && status.message === message) return;
  status = { state, message };
  listeners.forEach((l) => l());
}
let retry: (() => void) | null = null;

export function useWakeStatus() {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => status,
  );
}

function useWakeEnabled(): boolean {
  const [on, setOn] = useState(wakeEnabled);
  useEffect(() => {
    const sync = () => setOn(wakeEnabled());
    window.addEventListener("yarbis:wake", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("yarbis:wake", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  return on;
}

/** Una conversacion «Manos libres» por dia: no llena el historial ni crece sin fin. */
export async function handsFreeConversation(api: ApiClient): Promise<string> {
  const day = new Date().toLocaleDateString("sv"); // AAAA-MM-DD local
  try {
    const saved = JSON.parse(localStorage.getItem(CONVERSATION_KEY) ?? "null") as { id: string; day: string } | null;
    if (saved?.day === day) {
      await api.getConversation(saved.id);
      return saved.id;
    }
  } catch {
    /* borrada o ilegible: se crea otra */
  }
  const created = await api.createConversation({ title: "Manos libres" });
  try {
    localStorage.setItem(CONVERSATION_KEY, JSON.stringify({ id: created.id, day }));
  } catch {
    /* sin almacenamiento: se creara otra la proxima vez */
  }
  return created.id;
}

/**
 * «Oye Yarbis»: espera su nombre con el micro y, al oirlo, conversa sin abrir la ventana
 * (una pastilla flotante, o nada si la ventana esta oculta en la bandeja). Si dijiste algo
 * tras el nombre, va directo; tras responder, espera unos segundos por si sigues.
 */
export function HandsFree({ api }: { api: ApiClient }) {
  const enabled = useWakeEnabled();
  const appearance = useAppearance();
  const [busy, setBusy] = useState(micBusy);
  const [session, setSession] = useState<{ conversationId: string; first: string } | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // PC con la ventana cerrada: se conversa en la burbuja flotante (otra ventana).
  const [bubble, setBubble] = useState(false);
  const chat = useChat(api, session?.conversationId ?? null);
  const waking = useRef(false);

  useEffect(() => onMicClaims(() => setBusy(micBusy())), []);
  useEffect(() => {
    let off = () => {};
    void onVoiceBubbleClosed(() => setBubble(false)).then((stop) => (off = stop));
    return () => off();
  }, []);

  const wake = useCallback(
    async (rest: string) => {
      if (waking.current) return;
      waking.current = true;
      try {
        wakeChime();
        if (await mainWindowHidden()) {
          try {
            setBubble(true); // suelta el micro antes de que la burbuja lo abra
            await showVoiceBubble(rest);
            return;
          } catch {
            setBubble(false); // sin burbuja: la pastilla de siempre
          }
        }
        const conversationId = await handsFreeConversation(api);
        setExpanded(false);
        setSession({ conversationId, first: rest });
      } catch (e) {
        setStatus("error", micError(e));
      } finally {
        waking.current = false;
      }
    },
    [api],
  );

  // Escuchar mientras este activado, no se este conversando y nadie mas use el micro.
  const own = busy && !session; // el modo voz de un chat o el dictado
  useEffect(() => {
    if (!enabled) {
      setStatus("off");
      return;
    }
    if (session || bubble) {
      setStatus("talking");
      return;
    }
    if (own) {
      setStatus("off");
      return;
    }
    let alive = true;
    const listener = new WakeListener(
      api,
      (rest) => void wake(rest),
      (message) => {
        if (!alive) return;
        setStatus("error", message);
      },
    );
    listener
      .start()
      .then(() => alive && setStatus(touchDevice && !audioUnlocked() ? "silent" : "listening"))
      .catch(() => {
        // Sin toque previo el navegador (iPhone) no deja abrir el micro: se pide un toque.
        if (alive) setStatus("needs-tap");
      });
    const offUnlock = onAudioUnlocked(() => alive && status.state === "silent" && setStatus("listening"));
    return () => {
      alive = false;
      offUnlock();
      void listener.stop();
    };
  }, [api, enabled, session, bubble, own, wake, attempt]);

  useEffect(() => {
    retry = () => {
      primeAudio();
      setAttempt((n) => n + 1);
    };
    return () => {
      retry = null;
    };
  }, []);

  // Hasta que no carga la conversacion no se manda nada (la carga borraria el mensaje).
  const ready = session && chat.conversation?.id === session.conversationId;
  if (!ready) return <TapToListen name={appearance.assistant_name} />;
  return (
    <VoiceMode
      key={session.conversationId}
      api={api}
      chat={chat}
      assistantName={appearance.assistant_name}
      variant={expanded ? "full" : "compact"}
      firstMessage={session.first}
      idleCloseMs={expanded ? undefined : FOLLOW_UP_MS}
      onExpand={() => setExpanded(true)}
      onClose={() => {
        setSession(null);
        setExpanded(false);
      }}
    />
  );
}

/** Indicador en la barra lateral: escuchando su nombre, pide un toque, o un error. */
export function WakeIndicator() {
  const { state, message } = useWakeStatus();
  const { assistant_name: name } = useAppearance();
  if (state === "off" || state === "talking") return null;
  if (state === "listening") {
    return (
      <button
        type="button"
        className="btn-icon text-accent"
        aria-label={`Escuchando «${name}». Pulsa para dejar de escuchar`}
        title={`Escuchando «${name}» (pulsa para dejar de escuchar)`}
        onClick={() => setWakeEnabled(false)}
        data-testid="wake-indicator"
      >
        <Ear className="size-5 animate-pulse" />
      </button>
    );
  }
  if (state === "silent") {
    return (
      <button
        type="button"
        className="btn-icon text-warn"
        aria-label={`Escuchando «${name}». Toca una vez para que pueda hablarte`}
        title={`Escuchando «${name}». Toca una vez para que pueda hablarte`}
        onClick={() => primeAudio()}
        data-testid="wake-indicator"
      >
        <Ear className="size-5 animate-pulse" />
      </button>
    );
  }
  return (
    <button
      type="button"
      className="btn-icon text-warn"
      aria-label={state === "needs-tap" ? `Toca para escuchar «${name}»` : message}
      title={state === "needs-tap" ? `Toca para escuchar «${name}»` : `${message} Pulsa para reintentar.`}
      onClick={() => retry?.()}
      data-testid="wake-indicator"
    >
      <EarOff className="size-5" />
    </button>
  );
}

/** Movil: el navegador pide un toque para abrir el micro (al abrir la app). */
function TapToListen({ name }: { name: string }) {
  const { state } = useWakeStatus();
  if (state !== "needs-tap" && state !== "silent") return null;
  const silent = state === "silent";
  return (
    <div className="fixed bottom-[calc(env(safe-area-inset-bottom,0px)+7.5rem)] left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-full border border-border bg-bg/95 py-1 pr-1 pl-3 text-sm whitespace-nowrap shadow-lg backdrop-blur-md md:hidden">
      {/* "silent": ya escucha, pero el iPhone no deja sonar su voz hasta un toque. */}
      <button type="button" className="flex items-center gap-2" onClick={() => (silent ? primeAudio() : retry?.())}>
        <Ear className={`size-4 text-accent ${silent ? "animate-pulse" : ""}`} />
        {silent ? "Toca una vez para que pueda hablarte" : `Toca para escuchar «${name}»`}
      </button>
      <button type="button" className="btn-icon size-7" aria-label={`No escuchar «${name}»`} onClick={() => setWakeEnabled(false)}>
        <EarOff className="size-3.5" />
      </button>
    </div>
  );
}
