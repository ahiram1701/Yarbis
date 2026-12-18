import { useEffect, useRef, useState, type RefObject } from "react";

/** Pantalla tactil sin raton: en el movil se empieza con la camara de atras. */
export const touchDevice = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse) and (hover: none)").matches === true;

export type Facing = "user" | "environment";

/** Brillo medio (0-255) de una muestra pequena del video. */
export function brightness(video: HTMLVideoElement, canvas: HTMLCanvasElement): number {
  canvas.width = 32;
  canvas.height = 18;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return 255;
  ctx.drawImage(video, 0, 0, 32, 18);
  const data = ctx.getImageData(0, 0, 32, 18).data;
  let sum = 0;
  for (let i = 0; i < data.length; i += 4) sum += 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
  return sum / (data.length / 4);
}

type TorchCapabilities = MediaTrackCapabilities & { torch?: boolean };

/**
 * La camara en un <video>: abrirla con la orientacion pedida, cambiar de camara, saber
 * si hay mas de una, la linterna (si la tiene) y si hay poca luz.
 */
export function useCameraStream(video: RefObject<HTMLVideoElement | null>, { active = true, initial = (touchDevice ? "environment" : "user") as Facing } = {}) {
  const track = useRef<MediaStreamTrack | null>(null);
  const [facing, setFacing] = useState<Facing>(initial);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [dark, setDark] = useState(false);
  const [torch, setTorch] = useState<boolean | null>(null); // null: la camara no tiene linterna
  const [cameras, setCameras] = useState(2);

  useEffect(() => {
    if (!active) return;
    let stream: MediaStream | null = null;
    let gone = false;
    setReady(false);
    setTorch(null);
    setError(null);
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 } }, audio: false })
      .then((s) => {
        if (gone) return s.getTracks().forEach((t) => t.stop());
        stream = s;
        track.current = s.getVideoTracks()[0] ?? null;
        const caps = (track.current?.getCapabilities?.() ?? {}) as TorchCapabilities;
        setTorch(caps.torch ? false : null);
        const el = video.current;
        if (el) {
          el.srcObject = s;
          el.onplaying = () => !gone && setReady(true);
          void el.play().catch(() => undefined);
        }
        // Con permiso ya se ven todas: sin segunda camara, no se ofrece cambiar.
        void navigator.mediaDevices
          .enumerateDevices()
          .then((list) => !gone && setCameras(list.filter((d) => d.kind === "videoinput").length))
          .catch(() => undefined);
      })
      .catch((e: unknown) => setError(e instanceof Error && e.name === "NotAllowedError" ? "No hay permiso para usar la cámara." : `No pude abrir la cámara: ${String(e)}`));
    return () => {
      gone = true;
      track.current = null;
      if (video.current) video.current.onplaying = null;
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [facing, active, video]);

  // Aviso de poca luz: si no, una imagen negra parece un fallo.
  useEffect(() => {
    if (!active || !ready) return;
    const canvas = document.createElement("canvas");
    const timer = window.setInterval(() => {
      if (video.current?.videoWidth) setDark(brightness(video.current, canvas) < 18);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [active, ready, video]);

  const toggleTorch = async () => {
    if (torch === null || !track.current) return;
    try {
      await track.current.applyConstraints({ advanced: [{ torch: !torch } as MediaTrackConstraintSet] });
      setTorch(!torch);
    } catch {
      setTorch(null);
    }
  };

  const flip = () => setFacing((f) => (f === "user" ? "environment" : "user"));

  return { facing, flip, error, ready, dark, torch, toggleTorch, canFlip: cameras > 1 };
}
