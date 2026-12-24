import { Camera, CameraOff, Flashlight, Maximize2, Mic as MicIcon, MicOff, Settings2, Square, SwitchCamera, Volume2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ApiClient } from "../api/client";
import type { VoiceSettings } from "../api/types";
import type { useChat } from "../hooks/useChat";
import { useCameraStream } from "../lib/camera";
import { CLOUD_VOICES } from "../lib/model-choices";
import { touchDevice } from "../lib/camera";
import { Mic, Speaker, cleanForSpeech, isEcho, looksUnfinished, micError, primeAudio, splitSentences, systemVoices, yesOrNo } from "../lib/voice";
import { canUseCamera, grabFrame } from "./CameraCapture";
import { VoiceAvatar, type VoiceState } from "./VoiceAvatar";

type Chat = ReturnType<typeof useChat>;
type Phase = "preparing" | "listening" | "transcribing" | "thinking" | "speaking" | "paused" | "error";

const LABELS: Record<Phase, string> = {
  preparing: "Preparando la voz…",
  listening: "Te escucho",
  transcribing: "Entendiendo…",
  thinking: "Pensando…",
  speaking: "Hablando",
  paused: "En pausa",
  error: "No puedo usar la voz",
};

/** Voz alta: un poco mas de umbral (no oirse a si mismo) sin dejar de oirte. En la PC el
 * altavoz suele estar al lado del micro (sin cascos): algo mas. */
const SPEAKING_SENSITIVITY = touchDevice ? 1.6 : 2.2;
/** Cuanto tiempo se recuerda lo que dijo Yarbis para reconocer su propio eco. */
const ECHO_WINDOW_MS = 20_000;
/** Si la frase se quedo a medias ("y...", "este..."), cuanto esperar a que sigas. */
const UNFINISHED_WAIT_MS = 1500;

/**
 * Conversacion por voz manos libres: escucha, responde en voz alta y se deja interrumpir.
 *
 * `compact`: una pastilla flotante (la usa «Oye Yarbis»); `firstMessage` se manda nada mas
 * empezar y, con `idleCloseMs`, se cierra solo si tras responder no le dices nada.
 */
export function VoiceMode({
  api,
  chat,
  assistantName,
  onClose,
  variant = "full",
  firstMessage,
  idleCloseMs,
  onExpand,
}: {
  api: ApiClient;
  chat: Chat;
  assistantName: string;
  onClose: () => void;
  variant?: "full" | "compact";
  firstMessage?: string;
  idleCloseMs?: number;
  onExpand?: () => void;
}) {
  const [phase, setPhase] = useState<Phase>("preparing");
  const [detail, setDetail] = useState("");
  const [heard, setHeard] = useState("");
  const [sentence, setSentence] = useState(""); // lo que Yarbis dice ahora (subtitulos)
  const [muted, setMuted] = useState(false);
  // iPhone sin un toque: la respuesta no puede sonar hasta que toques.
  const [blocked, setBlocked] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const mutedRef = useRef(muted);
  mutedRef.current = muted;
  const [level, setLevel] = useState(0);
  const chatRef = useRef(chat);
  chatRef.current = chat;

  // "Yarbis ve tu camara": un fotograma por turno junto a lo que dices.
  const [seeing, setSeeing] = useState(false);
  const [bigCam, setBigCam] = useState(true);
  const [flash, setFlash] = useState(false);
  const cam = useRef<HTMLVideoElement>(null);
  const camera = useCameraStream(cam, { active: seeing });
  useEffect(() => {
    if (camera.error && seeing) {
      setSeeing(false);
      setDetail(camera.error);
    }
  }, [camera.error, seeing]);
  const snapshot = async () => {
    const video = cam.current;
    if (!seeing || !video?.videoWidth) return [];
    try {
      setFlash(true); // que se note cuando "mira"
      setTimeout(() => setFlash(false), 350);
      const info = await api.uploadAttachment(await grabFrame(video, 0.8), undefined, chat.conversation?.id);
      return [{ id: info.id, view: { name: info.name, mediaType: info.media_type } }];
    } catch {
      return [];
    }
  };
  const snapshotRef = useRef(snapshot);
  snapshotRef.current = snapshot;

  const phaseRef = useRef(phase);
  phaseRef.current = phase;
  const mic = useRef<Mic | null>(null);
  const speaker = useRef<Speaker | null>(null);
  const voice = useRef<VoiceSettings | null>(null);
  // Desde que item se lee la respuesta, cuanto texto ya se paso al lector, lo que queda a
  // medias y cuantas frases se han dicho (la primera se corta antes, para hablar ya).
  const turn = useRef<{ from: number; spoken: number; rest: string; waiting: boolean; said: number } | null>(null);
  const announced = useRef(new Set<string>());
  // Lo que Yarbis dijo hace poco: si el micro lo vuelve a oir, es su eco, no tu.
  const spoken = useRef<{ text: string; at: number }[]>([]);
  // «Dime sí o no» repetido: a la tercera se deja en los botones.
  const unclear = useRef(0);
  // Has empezado a hablar mientras respondia: la voz baja y, si sigues mas de ~0,6 s,
  // se calla y se cancela al momento. Si era ruido (una tos), sigue como si nada.
  const bargeIn = useRef(false);
  // Frase a medias esperando a que sigas ("quiero saber... eh...").
  const pending = useRef<{ text: string; timer: number | null }>({ text: "", timer: null });
  const handleRef = useRef<(wav: Blob) => Promise<void>>(async () => {});
  const processRef = useRef<(said: string) => Promise<void>>(async () => {});
  const first = useRef(firstMessage?.trim() ?? "");
  // Las frases se transcriben en orden y sin dejar de escuchar: si sigues hablando
  // mientras transcribe la anterior, no se pierde nada.
  const queue = useRef<Promise<void>>(Promise.resolve());
  const queued = useRef(0);

  // Pantalla encendida mientras hablais y, al volver a la app, el micro otra vez abierto.
  useEffect(() => {
    type Lock = { release: () => Promise<void> };
    const nav = navigator as Navigator & { wakeLock?: { request: (type: "screen") => Promise<Lock> } };
    let lock: Lock | null = null;
    const take = () => void nav.wakeLock?.request("screen").then((l) => (lock = l)).catch(() => undefined);
    take();
    const again = () => {
      if (document.visibilityState !== "visible") return;
      take();
      // El iPhone corta el micro al bloquear la pantalla: se reabre solo al desbloquear.
      const m = mic.current;
      if (m && !m.live && phaseRef.current !== "error" && phaseRef.current !== "preparing") {
        void m
          .start()
          .then(() => {
            setDetail("");
            if (!speaker.current?.busy && !chatRef.current.running) listen();
          })
          .catch(() => {
            setPhase("paused");
            setDetail("El micrófono se cerró. Pulsa el micro para seguir.");
          });
      }
    };
    document.addEventListener("visibilitychange", again);
    return () => {
      document.removeEventListener("visibilitychange", again);
      void lock?.release().catch(() => undefined);
    };
  }, []);

  const listen = () => {
    setPhase("listening");
    if (mic.current) {
      mic.current.detector.sensitivity = 1;
      mic.current.detector.freezeNoise = false;
    }
  };

  /** Callarse y cortar la respuesta ya (salvo si espera un permiso). */
  const cutOff = () => {
    speaker.current?.stop();
    const c = chatRef.current;
    if (c.running && !c.state.permissions.length) void c.cancel();
    turn.current = null;
  };

  // Arranque: ajustes, modelos (descarga si falta), micro.
  useEffect(() => {
    let alive = true;
    const start = async () => {
      const { settings } = await api.getSettings();
      voice.current = settings.voice;
      // Siempre: descarga lo que falte y deja los modelos cargados para la primera frase.
      let status = await api.voicePrepare();
      if (!status.stt_ready || !status.tts_ready || status.download.state === "downloading") {
        while (alive && status.download.state !== "ready" && status.download.state !== "error") {
          const pct = Math.round(status.download.progress * 100);
          setDetail(status.download.what ? `Descargando ${status.download.what}${pct ? ` (${pct} %)` : ""}…` : "");
          await new Promise((r) => setTimeout(r, 1000));
          status = await api.voiceStatus();
        }
        if (status.download.state === "error") throw new Error(status.download.error);
      }
      if (!alive) return;
      speaker.current = new Speaker({
        engine: settings.voice.tts,
        fetchAudio: (text) => api.speak(text),
        systemVoice: settings.voice.system_voice,
        speed: settings.voice.speed,
        language: settings.voice.language,
        onBlocked: setBlocked,
        onSentence: (text) => {
          setSentence(text);
          if (text) {
            const now = Date.now();
            spoken.current = [...spoken.current.filter((s) => now - s.at < ECHO_WINDOW_MS), { text, at: now }];
          }
        },
        onSpeaking: (on) => {
          if (on) setPhase("speaking");
          const d = mic.current?.detector;
          if (d) {
            d.sensitivity = on ? SPEAKING_SENSITIVITY : 1;
            d.freezeNoise = on; // su propio eco no es "ruido de fondo"
          }
        },
      });
      const m = new Mic({
        onLevel: (l) => setLevel(l),
        onSpeechStart: () => {
          // Sigues hablando: la frase a medias espera a esta.
          if (pending.current.timer !== null) {
            clearTimeout(pending.current.timer);
            pending.current.timer = null;
          }
          if (speaker.current?.busy) {
            bargeIn.current = true;
            speaker.current.duck(true);
          } else if (chatRef.current.running) {
            bargeIn.current = true;
          }
        },
        onSpeechHold: () => {
          // ~0,6 s de voz: no es una tos. En el movil se calla ya. En la PC puede ser su
          // propio eco por el altavoz: sigue con la voz baja hasta que la transcripcion lo diga.
          if (!touchDevice) return;
          if (bargeIn.current && (speaker.current?.busy || chatRef.current.running)) {
            cutOff();
            setPhase("listening");
          }
        },
        onUtterance: (wav) => {
          queued.current++;
          queue.current = queue.current
            .then(() => handleRef.current(wav))
            .finally(() => {
              queued.current--;
            });
        },
        onEnded: () => {
          // El sistema cerro el micro (pantalla bloqueada, llamada...): al volver se reabre.
          setPhase("paused");
          setDetail("El micrófono se cerró. Pulsa el micro para seguir.");
        },
      });
      mic.current = m;
      await m.start();
      if (alive) {
        setDetail("");
        // «Yarbis, ¿que hora es?»: lo que dijiste tras el nombre va directo.
        const said = first.current;
        first.current = "";
        if (said) void processRef.current(said);
        else listen();
      } else {
        await m.stop();
      }
    };
    start().catch((e: unknown) => {
      if (!alive) return;
      setPhase("error");
      setDetail(micError(e));
    });
    return () => {
      alive = false;
      speaker.current?.stop();
      if (pending.current.timer !== null) clearTimeout(pending.current.timer);
      void mic.current?.stop();
    };
  }, [api]);

  // Vuelve a lo que estaba haciendo (si lo oido era ruido).
  const resume = () => {
    speaker.current?.duck(false);
    if (speaker.current?.busy) setPhase("speaking");
    else if (chatRef.current.running) setPhase("thinking");
    else listen();
  };

  const lastReply = () => {
    const items = chatRef.current.state.items;
    for (let i = items.length - 1; i >= 0; i--) {
      const item = items[i];
      if (item.kind === "assistant" && item.text.trim()) return cleanForSpeech(item.text);
    }
    return "";
  };

  const handleUtterance = async (wav: Blob) => {
    if (!mic.current) return;
    const interrupting = bargeIn.current;
    bargeIn.current = false;
    if (!interrupting) setPhase("transcribing");
    try {
      // Lo ultimo que dijo Yarbis ayuda a Whisper a entender tu respuesta.
      const { text, other_voice } = await api.transcribe(wav, "voz.wav", lastReply(), true);
      // Hablo otra persona (con «Solo hacerme caso a mí»): ni caso, sigue escuchando.
      if (other_voice) return resume();
      const now = Date.now();
      const recent = spoken.current.filter((s) => now - s.at < ECHO_WINDOW_MS).map((s) => s.text);
      // Su propia voz devuelta por el altavoz: ni se interrumpe ni se manda como mensaje. Tambien
      // con un permiso pendiente (su «Di sí o no» no es tu respuesta); «sí» y «no» nunca son eco.
      if (text.trim() && isEcho(text, recent)) return resume();
      const said = [pending.current.text, text.trim()].filter(Boolean).join(" ");
      pending.current.text = "";
      if (!said) return resume();
      setHeard(said);
      if (interrupting || speaker.current?.busy || chatRef.current.running) cutOff();
      // Frase a medias: espera un poco por si sigues ("y...", "este...").
      if (looksUnfinished(said) && !chatRef.current.state.permissions.length) {
        pending.current.text = said;
        pending.current.timer = window.setTimeout(() => {
          pending.current.timer = null;
          // Ya estas diciendo (o se transcribe) la continuacion: se juntara con ella.
          if (queued.current > 0 || mic.current?.detector.speaking) return;
          const full = pending.current.text;
          pending.current.text = "";
          if (full) void process(full);
        }, UNFINISHED_WAIT_MS);
        listen();
        return;
      }
      await process(said);
    } catch (e) {
      setDetail(e instanceof Error ? e.message : String(e));
      listen();
    }
  };
  handleRef.current = handleUtterance;

  /** Lo dicho ya completo: responder a un permiso o mandarlo como mensaje. */
  const process = async (said: string) => {
    setHeard(said);
    setPhase("transcribing");
    const current = chatRef.current;
    const pendingPermission = current.state.permissions[0];
    if (pendingPermission) {
      const answer = yesOrNo(said);
      if (answer === null) {
        unclear.current++;
        // Nunca se manda como mensaje ni se cancela: espera tu respuesta.
        speaker.current?.say(unclear.current >= 3 ? "No te entiendo: pulsa Permitir o Denegar en la pantalla." : "Dime sí o no.");
        listen();
      } else {
        unclear.current = 0;
        speaker.current?.say(answer ? "Hecho." : "Vale, no lo hago.");
        // Controlar el equipo: el «sí» vale para toda la tarea (no pregunta en cada clic).
        await current.decide(pendingPermission.request_id, answer, answer && !!pendingPermission.task_grant);
        setPhase("thinking");
      }
      return;
    }
    // Si acabas de interrumpir, espera a que la ejecucion anterior termine.
    for (let i = 0; i < 40 && chatRef.current.busy; i++) await new Promise((r) => setTimeout(r, 100));
    turn.current = { from: chatRef.current.state.items.length, spoken: 0, rest: "", waiting: true, said: 0 };
    setPhase("thinking");
    const sent = await chatRef.current.send(said, await snapshotRef.current(), { voice: true });
    if (!sent) {
      turn.current = null;
      listen();
    }
  };

  processRef.current = process;

  // Manos libres: si tras responder no le dices nada, se cierra y vuelve a esperar su nombre.
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  useEffect(() => {
    if (!idleCloseMs || phase !== "listening" || chat.state.permissions.length || blocked) return;
    let timer = 0;
    const wait = () => {
      timer = window.setTimeout(() => {
        // Estas hablando o se esta transcribiendo algo: un poco mas.
        if (mic.current?.detector.speaking || queued.current > 0 || pending.current.text) wait();
        else onCloseRef.current();
      }, idleCloseMs);
    };
    wait();
    return () => clearTimeout(timer);
  }, [idleCloseMs, phase, chat.state.permissions.length, blocked]);

  // Lee la respuesta frase a frase mientras llega.
  useEffect(() => {
    const t = turn.current;
    if (!t) return;
    const text = chat.state.items
      .slice(t.from)
      .map((item) => (item.kind === "assistant" ? item.text : ""))
      .join("\n\n");
    const fresh = text.slice(t.spoken);
    t.spoken = text.length;
    const finished = !chat.busy && t.waiting && chat.state.items.length > t.from;
    const { ready, rest } = splitSentences(t.rest + fresh, finished, 24, t.said === 0);
    t.rest = rest;
    t.said += ready.length;
    ready.forEach((s) => speaker.current?.say(s));
    if (finished) {
      t.waiting = false;
      turn.current = null;
      // Fallo del modelo o del proveedor: decirlo, no quedarse en silencio.
      if (!text.trim() && chat.error) {
        setDetail(chat.error);
        speaker.current?.say("No he podido responder. Mira el mensaje en pantalla.");
      }
      void (speaker.current?.idle() ?? Promise.resolve()).then(() => {
        if (phaseRef.current === "listening" || phaseRef.current === "transcribing") return;
        if (voice.current?.auto_listen === false) setPhase("paused");
        else listen();
      });
    }
  }, [chat.state.items, chat.busy, chat.error]);

  // Permisos: se piden en voz alta y se responden con «sí» o «no».
  useEffect(() => {
    for (const p of chat.state.permissions) {
      if (announced.current.has(p.request_id)) continue;
      announced.current.add(p.request_id);
      unclear.current = 0;
      speaker.current?.say(
        p.task_grant === "computer"
          ? "¿Te dejo usar el ratón y el teclado durante media hora? Di sí o no."
          : `Necesito tu permiso para usar ${p.tool.replace(/_/g, " ")}. ¿Lo hago?`,
      );
    }
  }, [chat.state.permissions]);

  useEffect(() => {
    if (mic.current) mic.current.paused = muted;
  }, [muted]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const interrupt = () => {
    cutOff();
    listen();
  };
  const interruptRef = useRef(interrupt);
  interruptRef.current = interrupt;

  // Pantalla bloqueada: la respuesta sigue sonando y se puede parar desde ahi.
  useEffect(() => {
    const session = (navigator as Navigator & { mediaSession?: MediaSession }).mediaSession;
    if (!session || typeof MediaMetadata === "undefined") return;
    session.metadata = new MediaMetadata({ title: assistantName, artist: "Modo voz" });
    const stop = () => interruptRef.current();
    for (const action of ["pause", "stop"] as MediaSessionAction[]) {
      try {
        session.setActionHandler(action, stop);
      } catch {
        /* accion no soportada */
      }
    }
    return () => {
      session.metadata = null;
      for (const action of ["pause", "stop"] as MediaSessionAction[]) {
        try {
          session.setActionHandler(action, null);
        } catch {
          /* idem */
        }
      }
    };
  }, [assistantName]);

  const permission = chat.state.permissions[0];
  const label = phase === "paused" ? "Pulsa el micro para seguir" : LABELS[phase];
  const busyTalking = phase === "speaking" || phase === "thinking";
  const orbState: VoiceState =
    phase === "error" || phase === "paused" || muted ? "off" : phase === "speaking" ? "speaking" : phase === "thinking" || phase === "transcribing" ? "thinking" : phase === "listening" ? "listening" : "idle";
  const orbSize = seeing && bigCam ? 96 : 184;
  const allow = () => permission && void chat.decide(permission.request_id, true, !!permission.task_grant);
  const deny = () => permission && void chat.decide(permission.request_id, false);

  // El toque desbloquea el audio y lee lo que no pudo sonar.
  const hear = () => {
    primeAudio();
    speaker.current?.resume();
  };

  if (variant === "compact") {
    const line = permission ? `¿Uso ${permission.tool.replace(/_/g, " ")}? Di «sí» o «no».` : phase === "speaking" && sentence ? sentence : heard ? `Tú: «${heard}»` : detail;
    return createPortal(
      <div
        role="dialog"
        aria-label="Manos libres"
        data-testid="voice-compact"
        className="fixed bottom-[max(1rem,env(safe-area-inset-bottom))] left-1/2 z-50 flex w-[min(26rem,calc(100vw-1.5rem))] -translate-x-1/2 items-center gap-3 rounded-full border border-border bg-bg/95 py-1.5 pr-2 pl-1.5 shadow-lg backdrop-blur-md"
      >
        <button type="button" className="shrink-0 rounded-full" aria-label="Abrir el modo voz" title="Abrir el modo voz" onClick={onExpand}>
          <VoiceAvatar state={orbState} micLevel={muted ? 0 : level} speakerLevel={() => speaker.current?.level() ?? 0} size={44} />
        </button>
        <div className="min-w-0 flex-1" onClick={() => busyTalking && interrupt()}>
          <p className="truncate text-sm font-medium" aria-live="polite" data-testid="voice-phase">
            {label}
          </p>
          {line && <p className="truncate text-xs text-muted">{line}</p>}
        </div>
        {blocked ? (
          <button type="button" className="btn-primary px-2 py-1 text-xs" onClick={hear}>
            <Volume2 className="size-3.5" /> Toca para oír
          </button>
        ) : permission ? (
          <>
            <button type="button" className="btn-primary px-2 py-1 text-xs" onClick={allow}>
              Permitir
            </button>
            <button type="button" className="btn px-2 py-1 text-xs" onClick={deny}>
              No
            </button>
          </>
        ) : (
          onExpand && (
            <button type="button" className="btn-icon" aria-label="Abrir el modo voz" onClick={onExpand}>
              <Maximize2 className="size-4" />
            </button>
          )
        )}
        <button type="button" className="btn-icon" aria-label="Terminar" title="Terminar" onClick={onClose}>
          <X className="size-4" />
        </button>
      </div>,
      document.body,
    );
  }

  // En un portal sobre <body>: con el tema Holograma el <main> crea su propia capa
  // (z-index 1) y el boton del menu del movil quedaba encima del modo voz.
  return createPortal(
    <div role="dialog" aria-label="Modo voz" className="voice-mode fixed inset-0 z-50 flex flex-col items-center justify-between gap-4 bg-bg/95 px-6 pt-[max(1.5rem,env(safe-area-inset-top))] pb-[max(1.5rem,env(safe-area-inset-bottom))] backdrop-blur-md">
      <div className="flex w-full max-w-xl items-center justify-between">
        <button type="button" className="btn-icon" aria-label="Ajustes de la voz" aria-expanded={showSettings} title="Voz y velocidad" onClick={() => setShowSettings((v) => !v)}>
          <Settings2 className="size-5" />
        </button>
        <button type="button" className="btn-icon" aria-label="Salir del modo voz" title="Salir (Esc)" onClick={onClose}>
          <X className="size-5" />
        </button>
      </div>

      {showSettings && <VoiceQuickSettings api={api} speaker={speaker.current} onClose={() => setShowSettings(false)} />}

      {seeing && (
        <div className={`relative w-full max-w-xl overflow-hidden rounded-2xl bg-black ${bigCam ? "min-h-0 flex-1" : "h-32 max-w-[12rem]"}`}>
          <video
            ref={cam}
            autoPlay
            playsInline
            muted
            aria-label="Vista de la cámara"
            onClick={() => setBigCam((b) => !b)}
            className={`size-full object-cover ${camera.facing === "user" ? "-scale-x-100" : ""}`}
          />
          {flash && <div className="pointer-events-none absolute inset-0 border-4 border-accent bg-white/20" />}
          {camera.ready && camera.dark && (
            <p role="status" className="absolute inset-x-0 top-2 mx-auto w-fit rounded-full bg-black/60 px-3 py-1 text-xs text-white">
              Hay muy poca luz{camera.torch !== null ? ": prueba la linterna" : ""}
            </p>
          )}
          <div className="absolute right-2 bottom-2 flex gap-2">
            {camera.torch !== null && (
              <button
                type="button"
                className={`grid size-10 place-items-center rounded-full bg-black/55 text-white ${camera.torch ? "bg-yellow-300 text-black" : ""}`}
                aria-label={camera.torch ? "Apagar la linterna" : "Encender la linterna"}
                aria-pressed={camera.torch}
                onClick={() => void camera.toggleTorch()}
              >
                <Flashlight className="size-4" />
              </button>
            )}
            <button
              type="button"
              className="grid size-10 place-items-center rounded-full bg-black/55 text-white disabled:opacity-40"
              aria-label="Cambiar de cámara"
              disabled={!camera.canFlip}
              onClick={camera.flip}
            >
              <SwitchCamera className="size-4" />
            </button>
          </div>
        </div>
      )}

      {/* Tocar mientras habla o piensa: se calla y te escucha. */}
      <div
        className={`flex flex-col items-center gap-4 text-center ${busyTalking ? "cursor-pointer" : ""}`}
        onClick={() => busyTalking && interrupt()}
        title={busyTalking ? "Toca para interrumpir" : undefined}
      >
        <VoiceAvatar state={orbState} micLevel={muted ? 0 : level} speakerLevel={() => speaker.current?.level() ?? 0} size={orbSize} />
        <p className="text-lg font-medium" aria-live="polite" data-testid="voice-phase">
          {muted && phase === "listening" ? "Micrófono silenciado" : label}
        </p>
        {detail && <p className="max-w-md text-sm text-muted">{detail}</p>}
        {blocked && (
          <button type="button" className="btn-primary" onClick={hear}>
            <Volume2 className="size-4" /> Toca para oír la respuesta
          </button>
        )}
        {phase === "speaking" && sentence && (
          <p className="max-w-xl text-lg leading-snug" data-testid="voice-subtitle">
            {sentence}
          </p>
        )}
        {heard && (
          <p className="max-w-md text-sm text-muted" data-testid="voice-heard">
            Tú: «{heard}»
          </p>
        )}
        {busyTalking && <p className="text-xs text-muted">Habla o toca para interrumpir</p>}
        {permission && (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-border p-3 text-sm" onClick={(e) => e.stopPropagation()}>
            <span>
              {assistantName} quiere usar <b>{permission.tool}</b>. Di «sí» o «no».
            </span>
            <div className="flex gap-2">
              <button type="button" className="btn-primary" onClick={allow}>
                Permitir
              </button>
              <button type="button" className="btn" onClick={deny}>
                Denegar
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center gap-4">
        <button
          type="button"
          className={`btn-icon size-14 rounded-full border border-border ${muted ? "text-danger" : ""}`}
          aria-label={muted ? "Activar micrófono" : "Silenciar micrófono"}
          aria-pressed={muted}
          onClick={() => {
            primeAudio();
            if (phase === "paused") {
              setMuted(false);
              setDetail("");
              const m = mic.current;
              if (m && !m.live) {
                // Reabrir el micro que cerro el sistema.
                void m
                  .start()
                  .then(listen)
                  .catch((e: unknown) => {
                    setPhase("error");
                    setDetail(micError(e));
                  });
              } else listen();
            } else setMuted((m) => !m);
          }}
        >
          {muted ? <MicOff className="size-6" /> : <MicIcon className="size-6" />}
        </button>
        {canUseCamera() && (
          <button
            type="button"
            className={`btn-icon size-14 rounded-full border border-border ${seeing ? "text-accent" : ""}`}
            aria-label={seeing ? "Dejar de mostrar la cámara" : `${assistantName} ve tu cámara`}
            title={seeing ? "Dejar de mostrar la cámara" : `${assistantName} ve tu cámara (una foto por turno)`}
            aria-pressed={seeing}
            onClick={() => {
              setBigCam(true);
              setSeeing((v) => !v);
            }}
          >
            {seeing ? <CameraOff className="size-6" /> : <Camera className="size-6" />}
          </button>
        )}
        <button
          type="button"
          className="btn-icon size-14 rounded-full border border-border"
          aria-label="Interrumpir"
          title="Interrumpir"
          disabled={!busyTalking}
          onClick={interrupt}
        >
          <Square className="size-5 fill-current" />
        </button>
      </div>
    </div>,
    document.body,
  );
}

/** Voz y velocidad sin salir del modo voz (se guardan en los ajustes). */
function VoiceQuickSettings({ api, speaker, onClose }: { api: ApiClient; speaker: Speaker | null; onClose: () => void }) {
  const [voice, setVoice] = useState<VoiceSettings | null>(null);
  const [piper, setPiper] = useState<string[]>([]);
  const [system, setSystem] = useState(() => systemVoices());
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    void api.getSettings().then(({ settings }) => setVoice(settings.voice));
    void api.voiceStatus().then((s) => setPiper(s.piper_voices ?? []));
    if (typeof speechSynthesis !== "undefined") {
      const load = () => setSystem(systemVoices());
      speechSynthesis.addEventListener("voiceschanged", load);
      return () => speechSynthesis.removeEventListener("voiceschanged", load);
    }
  }, [api]);

  if (!voice) return null;
  const lang = (voice.language || "es").slice(0, 2);
  const options =
    voice.tts === "local"
      ? piper.map((v) => ({ value: v, label: v }))
      : voice.tts === "cloud"
        ? CLOUD_VOICES.map((v) => ({ value: v.value, label: v.value }))
        : system.filter((v) => v.lang.toLowerCase().startsWith(lang)).map((v) => ({ value: v.name, label: v.name }));
  const current = voice.tts === "local" ? voice.piper_voice : voice.tts === "cloud" ? voice.cloud_voice : voice.system_voice;
  const key = voice.tts === "local" ? "piper_voice" : voice.tts === "cloud" ? "cloud_voice" : "system_voice";

  const save = async (patch: Partial<VoiceSettings>) => {
    const next = { ...voice, ...patch };
    setVoice(next);
    setSaving(true);
    try {
      const { settings } = await api.getSettings();
      await api.putSettings({ ...settings, voice: next });
      speaker?.setOptions({ systemVoice: next.system_voice, speed: next.speed });
      // Voz de Piper nueva: que se descargue y cargue ya, no en la primera frase.
      if (patch.piper_voice) await api.voicePrepare();
    } finally {
      setSaving(false);
    }
  };

  const tryIt = () => {
    primeAudio();
    speaker?.stop();
    speaker?.say("Hola, así sueno ahora.");
  };

  return (
    <div role="group" aria-label="Voz y velocidad" className="w-full max-w-sm rounded-xl border border-border bg-panel p-4 text-left text-sm shadow-lg">
      <label className="mb-3 flex flex-col gap-1">
        <span className="text-muted">Voz</span>
        <select className="input" aria-label="Voz de las respuestas" value={current} disabled={saving} onChange={(e) => void save({ [key]: e.target.value })}>
          {voice.tts === "system" && <option value="">La del sistema</option>}
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <label className="mb-3 flex flex-col gap-1">
        <span className="text-muted">Velocidad: {voice.speed.toFixed(2)}×</span>
        <input
          type="range"
          min={0.75}
          max={1.5}
          step={0.05}
          aria-label="Velocidad de la voz"
          value={voice.speed}
          onChange={(e) => setVoice({ ...voice, speed: Number(e.target.value) })}
          onPointerUp={() => void save({ speed: voice.speed })}
          onKeyUp={() => void save({ speed: voice.speed })}
        />
      </label>
      <div className="flex justify-between gap-2">
        <button type="button" className="btn" onClick={tryIt}>
          Probar
        </button>
        <button type="button" className="btn btn-primary" onClick={onClose}>
          Listo
        </button>
      </div>
    </div>
  );
}
