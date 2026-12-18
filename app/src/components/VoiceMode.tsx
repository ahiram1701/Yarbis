import { Camera, CameraOff, Mic as MicIcon, MicOff, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { VoiceSettings } from "../api/types";
import type { useChat } from "../hooks/useChat";
import { Mic, Speaker, cleanForSpeech, primeAudio, splitSentences, yesOrNo } from "../lib/voice";
import { Avatar } from "./Avatar";
import { canUseCamera, grabFrame } from "./CameraCapture";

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

/** Conversacion por voz manos libres: escucha, responde en voz alta y se deja interrumpir. */
export function VoiceMode({ api, chat, assistantName, onClose }: { api: ApiClient; chat: Chat; assistantName: string; onClose: () => void }) {
  const [phase, setPhase] = useState<Phase>("preparing");
  const [detail, setDetail] = useState("");
  const [heard, setHeard] = useState("");
  const [muted, setMuted] = useState(false);
  const mutedRef = useRef(muted);
  mutedRef.current = muted;
  const [level, setLevel] = useState(0);
  const chatRef = useRef(chat);
  chatRef.current = chat;
  // "Yarbis ve tu camara": un fotograma por turno junto a lo que dices.
  const [seeing, setSeeing] = useState(false);
  const cam = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (!seeing) return;
    let stream: MediaStream | null = null;
    let gone = false;
    navigator.mediaDevices
      .getUserMedia({ video: { width: { ideal: 1280 } }, audio: false })
      .then((s) => {
        if (gone) return s.getTracks().forEach((t) => t.stop());
        stream = s;
        if (cam.current) {
          cam.current.srcObject = s;
          void cam.current.play();
        }
      })
      .catch((e: unknown) => {
        setSeeing(false);
        setDetail(`No pude abrir la cámara: ${String(e)}`);
      });
    return () => {
      gone = true;
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [seeing]);
  const snapshot = async () => {
    const video = cam.current;
    if (!video?.videoWidth) return [];
    try {
      const info = await api.uploadAttachment(await grabFrame(video, 0.8));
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
  // Desde que item se lee la respuesta, cuanto texto ya se paso al lector y lo que queda a medias.
  const turn = useRef<{ from: number; spoken: number; rest: string; waiting: boolean } | null>(null);
  const announced = useRef(new Set<string>());
  // Has empezado a hablar mientras respondia: la voz baja y, si de verdad dices algo,
  // se corta. Si era ruido (una tos, un portazo), sigue como si nada.
  const bargeIn = useRef(false);
  const handleRef = useRef<(wav: Blob) => Promise<void>>(async () => {});

  // Pantalla encendida mientras hablais: en el movil, al apagarse se corta el micro.
  useEffect(() => {
    type Lock = { release: () => Promise<void> };
    const nav = navigator as Navigator & { wakeLock?: { request: (type: "screen") => Promise<Lock> } };
    let lock: Lock | null = null;
    const take = () => void nav.wakeLock?.request("screen").then((l) => (lock = l)).catch(() => undefined);
    take();
    const again = () => document.visibilityState === "visible" && take();
    document.addEventListener("visibilitychange", again);
    return () => {
      document.removeEventListener("visibilitychange", again);
      void lock?.release().catch(() => undefined);
    };
  }, []);

  const listen = () => {
    setPhase("listening");
    if (mic.current) mic.current.detector.sensitivity = 1;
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
        onSpeaking: (on) => {
          if (on) setPhase("speaking");
          if (mic.current) mic.current.detector.sensitivity = on ? 2.5 : 1; // que no se oiga a si mismo
        },
      });
      const m = new Mic({
        onLevel: (l) => setLevel(l),
        onSpeechStart: () => {
          if (speaker.current?.busy) {
            bargeIn.current = true;
            speaker.current.duck(true);
          } else if (chatRef.current.running) {
            bargeIn.current = true;
          }
        },
        onUtterance: (wav) => void handleRef.current(wav),
        onEnded: () => {
          // El sistema cerro el micro (pantalla bloqueada, llamada...): esperar a que lo reabras.
          setPhase("paused");
          setDetail("El micrófono se cerró. Pulsa el micro para seguir.");
        },
      });
      mic.current = m;
      await m.start();
      if (alive) {
        setDetail("");
        listen();
      } else {
        await m.stop();
      }
    };
    start().catch((e: unknown) => {
      if (!alive) return;
      setPhase("error");
      setDetail(e instanceof Error ? e.message : String(e));
    });
    return () => {
      alive = false;
      speaker.current?.stop();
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

  const handleUtterance = async (wav: Blob) => {
    const m = mic.current;
    if (!m) return;
    m.paused = true;
    const interrupting = bargeIn.current;
    bargeIn.current = false;
    if (!interrupting) setPhase("transcribing");
    try {
      const { text } = await api.transcribe(wav);
      const said = text.trim();
      if (!said) return resume();
      setHeard(said);
      if (interrupting || speaker.current?.busy || chatRef.current.running) {
        // Interrupcion de verdad: se calla y para la respuesta (salvo si espera permiso).
        speaker.current?.stop();
        if (chatRef.current.running && !chatRef.current.state.permissions.length) await chatRef.current.cancel();
        turn.current = null;
      }
      setPhase("transcribing");
      const current = chatRef.current;
      const pendingPermission = current.state.permissions[0];
      if (pendingPermission) {
        const answer = yesOrNo(said);
        if (answer === null) {
          speaker.current?.say("Dime sí o no.");
        } else {
          speaker.current?.say(answer ? "Hecho." : "Vale, no lo hago.");
          await current.decide(pendingPermission.request_id, answer);
          setPhase("thinking");
        }
        return;
      }
      // Si acabas de interrumpir, espera a que la ejecucion anterior termine.
      for (let i = 0; i < 40 && chatRef.current.busy; i++) await new Promise((r) => setTimeout(r, 100));
      turn.current = { from: chatRef.current.state.items.length, spoken: 0, rest: "", waiting: true };
      setPhase("thinking");
      const sent = await chatRef.current.send(said, await snapshotRef.current(), { voice: true });
      if (!sent) {
        turn.current = null;
        listen();
      }
    } catch (e) {
      setDetail(e instanceof Error ? e.message : String(e));
      listen();
    } finally {
      if (mic.current) mic.current.paused = mutedRef.current;
    }
  };
  handleRef.current = handleUtterance;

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
    const { ready, rest } = splitSentences(t.rest + fresh, finished);
    t.rest = rest;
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
      speaker.current?.say(`Necesito tu permiso para usar ${p.tool.replace(/_/g, " ")}. ¿Lo hago?`);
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
    speaker.current?.stop();
    if (chat.running) void chat.cancel();
    turn.current = null;
    listen();
  };

  const lastAssistant = [...chat.state.items].reverse().find((i) => i.kind === "assistant");
  const reply = lastAssistant?.kind === "assistant" ? cleanForSpeech(lastAssistant.text) : "";
  const permission = chat.state.permissions[0];
  const label = phase === "paused" ? "Pulsa el micro para seguir" : LABELS[phase];

  return (
    <div role="dialog" aria-label="Modo voz" className="voice-mode fixed inset-0 z-50 flex flex-col items-center justify-between bg-bg/95 px-6 py-10 backdrop-blur-md">
      <div className="flex w-full max-w-xl justify-end">
        <button type="button" className="btn-icon" aria-label="Salir del modo voz" title="Salir (Esc)" onClick={onClose}>
          <X className="size-5" />
        </button>
      </div>

      <div className="flex flex-col items-center gap-6 text-center">
        <div
          className="rounded-full transition-transform duration-100"
          style={{ transform: `scale(${phase === "listening" && !muted ? 1 + level * 0.25 : 1})` }}
        >
          <Avatar size={168} live thinking={phase === "thinking" || phase === "transcribing"} speaking={phase === "speaking"} />
        </div>
        <p className="text-lg font-medium" aria-live="polite" data-testid="voice-phase">
          {muted && phase === "listening" ? "Micrófono silenciado" : label}
        </p>
        {detail && <p className="max-w-md text-sm text-muted">{detail}</p>}
        {heard && (
          <p className="max-w-md text-sm text-muted" data-testid="voice-heard">
            Tú: «{heard}»
          </p>
        )}
        {reply && (phase === "speaking" || phase === "thinking") && (
          <p className="line-clamp-4 max-w-xl text-base">{reply.slice(-400)}</p>
        )}
        {permission && (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-border p-3 text-sm">
            <span>
              {assistantName} quiere usar <b>{permission.tool}</b>. Di «sí» o «no».
            </span>
            <div className="flex gap-2">
              <button type="button" className="btn-primary" onClick={() => void chat.decide(permission.request_id, true)}>
                Permitir
              </button>
              <button type="button" className="btn" onClick={() => void chat.decide(permission.request_id, false)}>
                Denegar
              </button>
            </div>
          </div>
        )}
      </div>

      {seeing && <video ref={cam} playsInline muted aria-label="Vista de la cámara" className="h-28 rounded-lg bg-black object-cover" />}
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
                    setDetail(e instanceof Error ? e.message : String(e));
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
            onClick={() => setSeeing((v) => !v)}
          >
            {seeing ? <CameraOff className="size-6" /> : <Camera className="size-6" />}
          </button>
        )}
        <button
          type="button"
          className="btn-icon size-14 rounded-full border border-border"
          aria-label="Interrumpir"
          title="Interrumpir"
          disabled={phase !== "speaking" && phase !== "thinking"}
          onClick={interrupt}
        >
          <Square className="size-5 fill-current" />
        </button>
      </div>
    </div>
  );
}
