import { Download, Loader2, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { Settings, VoiceSettings, VoiceStatus } from "../api/types";
import { CLOUD_STT_MODELS, CLOUD_TTS_MODELS, CLOUD_VOICES, isSttModel, isTtsModel, mergeChoices, useRemoteList } from "../lib/model-choices";
import { Speaker, primeAudio, systemVoices } from "../lib/voice";
import { lastWakeText, onWakeText, setWakeEnabled, wakeEnabled } from "../lib/wake";
import { ChoiceInput } from "./ChoiceInput";

const WHISPER: { id: VoiceSettings["whisper_model"]; label: string }[] = [
  { id: "tiny", label: "Mínimo (75 MB, muy rápido pero entiende mal)" },
  { id: "base", label: "Básico (145 MB, rápido)" },
  { id: "small", label: "Bueno (480 MB, más preciso pero unas 3 veces más lento)" },
  { id: "medium", label: "Muy bueno (1,5 GB, lento sin GPU)" },
  { id: "large-v3-turbo", label: "El mejor (1,6 GB, lento sin GPU)" },
];

/** Ajustes → Voz: quién te entiende, quién habla y con qué voz. */
export function VoiceSection({ api, settings, update }: { api: ApiClient; settings: Settings; update: (patch: Partial<Settings>) => void }) {
  const voice = settings.voice;
  const set = (patch: Partial<VoiceSettings>) => update({ voice: { ...voice, ...patch } });
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>(() => systemVoices());
  const [testing, setTesting] = useState(false);
  const cloudProviders = settings.providers.filter((p) => p.kind === "openai_compat");
  // Como el motor: el proveedor elegido o el predeterminado.
  const cloudId = voice.stt === "cloud" || voice.tts === "cloud" ? voice.cloud_provider || settings.default_provider : "";
  const cloudModels = useRemoteList(cloudId ? () => api.listModels(cloudId).then((list) => list.map((m) => m.id)) : null, [cloudId]);

  useEffect(() => {
    if (typeof speechSynthesis === "undefined") return;
    const load = () => setVoices(systemVoices());
    speechSynthesis.addEventListener("voiceschanged", load);
    return () => speechSynthesis.removeEventListener("voiceschanged", load);
  }, []);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      const next = await api.voiceStatus().catch(() => null);
      if (!alive) return;
      setStatus(next);
      if (next?.download.state === "downloading") setTimeout(() => void poll(), 1000);
    };
    void poll();
    return () => {
      alive = false;
    };
  }, [api, voice.stt, voice.tts, voice.whisper_model, voice.piper_voice, voice.cloud_provider]);

  const prepare = async () => {
    setStatus(await api.voicePrepare());
    const tick = async () => {
      const next = await api.voiceStatus();
      setStatus(next);
      if (next.download.state === "downloading") setTimeout(() => void tick(), 1000);
    };
    setTimeout(() => void tick(), 800);
  };

  const test = async () => {
    setTesting(true);
    const speaker = new Speaker({
      engine: voice.tts,
      fetchAudio: (text) => api.speak(text),
      systemVoice: voice.system_voice,
      speed: voice.speed,
      language: voice.language,
    });
    speaker.say(`Hola, soy ${settings.appearance.assistant_name}. Así sueno.`);
    await speaker.idle();
    setTesting(false);
  };

  const spanishFirst = [...voices].sort((a, b) => Number(b.lang.startsWith("es")) - Number(a.lang.startsWith("es")));
  const needsLocal = voice.stt === "local" || voice.tts === "local";
  const downloading = status?.download.state === "downloading";

  return (
    <section className="space-y-4">
      <h2 className="section-title">Voz</h2>
      <p className="text-sm text-muted">
        Pulsa el micrófono del chat para dictar, o la onda para hablar con {settings.appearance.assistant_name} manos libres: te
        escucha, responde en voz alta y puedes interrumpirle hablando.
      </p>

      <label className="field">
        <span>Quién te entiende</span>
        <select className="input" aria-label="Reconocimiento de voz" value={voice.stt} onChange={(e) => set({ stt: e.target.value as VoiceSettings["stt"] })}>
          <option value="local">En tu equipo (Whisper, privado, sin conexión)</option>
          <option value="cloud">En la nube (OpenAI, Groq u otro compatible)</option>
        </select>
      </label>
      {voice.stt === "local" && (
        <label className="field">
          <span>Modelo de Whisper</span>
          <select className="input" aria-label="Modelo de Whisper" value={voice.whisper_model} onChange={(e) => set({ whisper_model: e.target.value as VoiceSettings["whisper_model"] })}>
            {WHISPER.map((w) => (
              <option key={w.id} value={w.id}>
                {w.label}
              </option>
            ))}
          </select>
          {voice.whisper_model === "tiny" && (
            <span className="mt-1 block text-xs text-warn" role="note">
              El mínimo se equivoca mucho con frases normales. Para conversar y para «Oye {settings.appearance.assistant_name}» usa «Básico» o mejor.
            </span>
          )}
        </label>
      )}

      <label className="field">
        <span>Quién habla</span>
        <select className="input" aria-label="Voz de las respuestas" value={voice.tts} onChange={(e) => set({ tts: e.target.value as VoiceSettings["tts"] })}>
          <option value="system">Voces del sistema (al instante)</option>
          <option value="local">En tu equipo (Piper, natural y sin conexión)</option>
          <option value="cloud">En la nube (OpenAI u otro compatible)</option>
        </select>
      </label>
      {voice.tts === "system" && (
        <label className="field">
          <span>Voz del sistema</span>
          <select className="input" aria-label="Voz del sistema" value={voice.system_voice} onChange={(e) => set({ system_voice: e.target.value })}>
            <option value="">La predeterminada</option>
            {spanishFirst.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name} ({v.lang})
              </option>
            ))}
          </select>
        </label>
      )}
      {voice.tts === "local" && (
        <label className="field">
          <span>Voz de Piper</span>
          <select className="input" aria-label="Voz de Piper" value={voice.piper_voice} onChange={(e) => set({ piper_voice: e.target.value })}>
            {(status?.piper_voices ?? [voice.piper_voice]).map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </label>
      )}

      {(voice.stt === "cloud" || voice.tts === "cloud") && (
        <div className="space-y-2 rounded-lg border border-border p-3">
          <label className="field">
            <span>Proveedor en la nube</span>
            <select className="input" aria-label="Proveedor de voz" value={voice.cloud_provider} onChange={(e) => set({ cloud_provider: e.target.value })}>
              <option value="">El predeterminado</option>
              {cloudProviders.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label || p.id}
                </option>
              ))}
            </select>
          </label>
          <div className="grid gap-2 sm:grid-cols-3">
            {voice.stt === "cloud" && (
              <div className="field">
                <span>Modelo para entender</span>
                <ChoiceInput
                  label="Modelo de transcripción"
                  value={voice.cloud_stt_model}
                  choices={mergeChoices(CLOUD_STT_MODELS, cloudModels.items.filter(isSttModel))}
                  loading={cloudModels.loading}
                  onRefresh={cloudModels.refresh}
                  onChange={(cloud_stt_model) => set({ cloud_stt_model })}
                />
              </div>
            )}
            {voice.tts === "cloud" && (
              <>
                <div className="field">
                  <span>Modelo de voz</span>
                  <ChoiceInput
                    label="Modelo de voz"
                    value={voice.cloud_tts_model}
                    choices={mergeChoices(CLOUD_TTS_MODELS, cloudModels.items.filter(isTtsModel))}
                    loading={cloudModels.loading}
                    onRefresh={cloudModels.refresh}
                    onChange={(cloud_tts_model) => set({ cloud_tts_model })}
                  />
                </div>
                <div className="field">
                  <span>Voz</span>
                  <ChoiceInput label="Nombre de la voz" value={voice.cloud_voice} choices={CLOUD_VOICES} onChange={(cloud_voice) => set({ cloud_voice })} />
                </div>
              </>
            )}
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field">
          <span>Velocidad: {voice.speed.toFixed(1)}×</span>
          <input type="range" min={0.5} max={2} step={0.1} aria-label="Velocidad de la voz" value={voice.speed} onChange={(e) => set({ speed: Number(e.target.value) })} />
        </label>
        <label className="field">
          <span>Idioma al entender</span>
          <select className="input" aria-label="Idioma de la voz" value={voice.language} onChange={(e) => set({ language: e.target.value })}>
            <option value="es">Español</option>
            <option value="en">Inglés</option>
            <option value="">Detectar solo</option>
          </select>
        </label>
      </div>
      <label className="flex items-center justify-between gap-3 text-sm">
        <span>Modo voz: volver a escuchar después de cada respuesta</span>
        <input type="checkbox" role="switch" className="switch" aria-label="Volver a escuchar" checked={voice.auto_listen} onChange={(e) => set({ auto_listen: e.target.checked })} />
      </label>
      <WakeToggle name={settings.appearance.assistant_name} local={voice.stt === "local"} />

      <div className="flex flex-wrap items-center gap-2" data-testid="voice-status">
        {needsLocal && status && !status.local_installed && (
          <p className="text-sm text-danger">Esta instalación no incluye la voz local: usa la nube o las voces del sistema.</p>
        )}
        {needsLocal && status?.local_installed && (
          <button type="button" className="btn" disabled={downloading || (status.stt_ready && status.tts_ready)} onClick={() => void prepare()}>
            {downloading ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}
            {status.stt_ready && status.tts_ready
              ? "Voz lista"
              : downloading
                ? `Descargando ${status.download.what} ${Math.round(status.download.progress * 100) || ""}${status.download.progress ? " %" : ""}`
                : "Preparar voz (descarga los modelos)"}
          </button>
        )}
        <button type="button" className="btn" disabled={testing || (voice.tts !== "system" && !status?.tts_ready)} onClick={() => void test()}>
          <Volume2 className="size-4" /> {testing ? "Hablando…" : "Probar voz"}
        </button>
        {status?.download.state === "error" && <span className="text-sm text-danger">{status.download.error}</span>}
      </div>
    </section>
  );
}

/** «Oye Yarbis» en este dispositivo (cada uno decide: la PC y el celular). */
function WakeToggle({ name, local }: { name: string; local: boolean }) {
  const [on, setOn] = useState(wakeEnabled);
  const [heard, setHeard] = useState(lastWakeText);
  useEffect(() => onWakeText(() => setHeard(lastWakeText())), []);
  useEffect(() => {
    const sync = () => setOn(wakeEnabled());
    window.addEventListener("yarbis:wake", sync);
    return () => window.removeEventListener("yarbis:wake", sync);
  }, []);
  return (
    <div className="space-y-1">
      <label className="flex items-center justify-between gap-3 text-sm">
        <span>Escuchar «{name}» en este dispositivo</span>
        <input
          type="checkbox"
          role="switch"
          className="switch"
          aria-label={`Escuchar «${name}» en este dispositivo`}
          checked={on && local}
          disabled={!local}
          onChange={(e) => {
            primeAudio(); // este toque desbloquea el audio en el iPhone
            setWakeEnabled(e.target.checked);
          }}
        />
      </label>
      <p className="text-xs text-muted">
        {local
          ? `Di «${name}» (o «Oye ${name}, …») y te contesta sin abrir nada. Lo que se habla se entiende en tu computadora y no sale de ella. En el iPhone solo funciona con ${name} abierto y la pantalla encendida.`
          : "Necesita la voz local (Entender: «En tu equipo»): así nada de lo que se habla sale de tu computadora."}
      </p>
      {on && local && (
        <p className="text-xs text-muted" data-testid="wake-heard">
          {heard ? (
            <>
              Lo último que oí: <q className="text-fg">{heard}</q>
            </>
          ) : (
            "Aún no he oído nada aquí."
          )}
        </p>
      )}
    </div>
  );
}
