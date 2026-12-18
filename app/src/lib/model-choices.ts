import { useCallback, useEffect, useState } from "react";
import type { Choice } from "../components/ChoiceInput";

/**
 * Listas para elegir modelos de imagen y de voz sin escribirlos: las conocidas de cada
 * servicio, mas las que devuelva el proveedor configurado (filtradas por tipo).
 */

export const OPENAI_IMAGE_MODELS: Choice[] = [
  { value: "gpt-image-1", label: "gpt-image-1 (OpenAI, el mejor)" },
  { value: "gpt-image-1-mini", label: "gpt-image-1-mini (OpenAI, más barato)" },
  { value: "dall-e-3", label: "dall-e-3 (OpenAI)" },
  { value: "dall-e-2", label: "dall-e-2 (OpenAI, edita imágenes)" },
];

export const PUTER_IMAGE_MODELS: Choice[] = [
  { value: "gpt-image-1", label: "gpt-image-1 (OpenAI)" },
  { value: "dall-e-3", label: "dall-e-3 (OpenAI)" },
  { value: "gemini-2.5-flash-image-preview", label: "Gemini 2.5 Flash Image (Google)" },
  { value: "black-forest-labs/FLUX.1-schnell", label: "FLUX.1 schnell (rápido)" },
  { value: "black-forest-labs/FLUX.1-dev", label: "FLUX.1 dev" },
  { value: "stabilityai/stable-diffusion-xl-base-1.0", label: "Stable Diffusion XL" },
];

export const CLOUD_STT_MODELS: Choice[] = [
  { value: "gpt-4o-mini-transcribe", label: "gpt-4o-mini-transcribe (OpenAI)" },
  { value: "gpt-4o-transcribe", label: "gpt-4o-transcribe (OpenAI, el mejor)" },
  { value: "whisper-1", label: "whisper-1 (OpenAI)" },
  { value: "whisper-large-v3-turbo", label: "whisper-large-v3-turbo (Groq, rápido)" },
  { value: "whisper-large-v3", label: "whisper-large-v3 (Groq)" },
];

export const CLOUD_TTS_MODELS: Choice[] = [
  { value: "gpt-4o-mini-tts", label: "gpt-4o-mini-tts (OpenAI, natural)" },
  { value: "tts-1", label: "tts-1 (OpenAI, rápido)" },
  { value: "tts-1-hd", label: "tts-1-hd (OpenAI, mejor calidad)" },
];

export const CLOUD_VOICES: Choice[] = ["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"].map(
  (v) => ({ value: v }),
);

const IMAGE_MODEL = /(image|dall-?e|flux|stable-?diffusion|sdxl|imagen|kandinsky|playground)/i;
const STT_MODEL = /(whisper|transcri)/i;
const TTS_MODEL = /(tts|speech|voice)/i;

export const isImageModel = (id: string) => IMAGE_MODEL.test(id);
export const isSttModel = (id: string) => STT_MODEL.test(id);
export const isTtsModel = (id: string) => TTS_MODEL.test(id) && !STT_MODEL.test(id);

/** Conocidas primero (con su descripcion) y luego las del proveedor que no estaban. */
export function mergeChoices(known: Choice[], found: string[]): Choice[] {
  const seen = new Set(known.map((c) => c.value));
  return [...known, ...found.filter((id) => !seen.has(id)).sort().map((value) => ({ value }))];
}

/** Carga una lista remota (modelos del proveedor, checkpoints de ComfyUI) con estado. */
export function useRemoteList(load: (() => Promise<string[]>) | null, deps: unknown[]) {
  const [items, setItems] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!load) {
      setItems([]);
      setError(null);
      return;
    }
    let alive = true;
    setLoading(true);
    load()
      .then((list) => {
        if (!alive) return;
        setItems(list);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setItems([]);
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `deps` describe cuando recargar
  }, [...deps, tick]);

  const refresh = useCallback(() => setTick((n) => n + 1), []);
  return { items, loading, error, refresh };
}
