import { Camera, Flashlight, Loader2, RotateCcw, SwitchCamera, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { touchDevice, useCameraStream } from "../lib/camera";
import { createPortal } from "react-dom";

export function canUseCamera(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

/** Saca un fotograma del video como JPEG. */
export async function grabFrame(video: HTMLVideoElement, quality = 0.9): Promise<File> {
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d")?.drawImage(video, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  if (!blob) throw new Error("No pude sacar la foto");
  const stamp = new Date().toTimeString().slice(0, 8).replaceAll(":", "");
  return new File([blob], `camara-${stamp}.jpg`, { type: "image/jpeg" });
}

/** Visor de la cámara: hacer una foto, revisarla y adjuntarla al mensaje. */
export function CameraCapture({ onPhoto, onClose }: { onPhoto: (file: File) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const { facing, flip, error: camError, ready, dark, torch, toggleTorch, canFlip } = useCameraStream(video);
  const [shotError, setShotError] = useState<string | null>(null);
  const error = camError ?? shotError;
  const [photo, setPhoto] = useState<{ file: File; url: string } | null>(null);
  const touch = touchDevice;

  useEffect(() => () => {
    if (photo) URL.revokeObjectURL(photo.url);
  }, [photo]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const shoot = async () => {
    if (!video.current?.videoWidth) return;
    try {
      const file = await grabFrame(video.current);
      setPhoto({ file, url: URL.createObjectURL(file) });
    } catch (e) {
      setShotError(String(e));
    }
  };

  const round = "grid size-12 place-items-center rounded-full bg-black/50 text-white backdrop-blur disabled:opacity-40";

  // En el body: dentro del cuadro de mensaje (con su filtro de cristal) 'fixed' no cubre la pantalla.
  return createPortal(
    <div role="dialog" aria-label="Cámara" className={`fixed inset-0 z-50 grid place-items-center bg-black ${touch ? "" : "bg-black/80 p-4"}`}>
      <div className={`relative flex flex-col overflow-hidden bg-black ${touch ? "size-full" : "w-full max-w-2xl rounded-xl border border-border shadow-xl"}`}>
        <div className={`relative ${touch ? "min-h-0 flex-1" : "aspect-video w-full"}`}>
          {error ? (
            <p className="grid size-full place-items-center p-6 text-center text-sm text-danger">{error}</p>
          ) : (
            <>
              <video
                ref={video}
                autoPlay
                playsInline
                muted
                // La frontal se ve como un espejo; la foto sale al derecho.
                className={`size-full object-contain ${facing === "user" ? "-scale-x-100" : ""} ${photo ? "invisible" : ""}`}
              />
              {photo && <img src={photo.url} alt="Foto hecha" className="absolute inset-0 size-full object-contain" />}
              {!ready && !photo && (
                <p className="absolute inset-0 grid place-items-center text-sm text-white/80">
                  <span className="flex items-center gap-2">
                    <Loader2 className="size-4 animate-spin" /> Abriendo la cámara…
                  </span>
                </p>
              )}
              {ready && dark && !photo && (
                <p role="status" className="absolute inset-x-0 top-[max(1rem,env(safe-area-inset-top))] mx-auto w-fit rounded-full bg-black/60 px-3 py-1 text-sm text-white">
                  Hay muy poca luz{torch !== null ? ": prueba la linterna" : ""}
                </p>
              )}
            </>
          )}
        </div>
        <div className="flex items-center justify-around gap-3 bg-black px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          {photo ? (
            <>
              <button type="button" className="btn inline-flex items-center gap-2 whitespace-nowrap text-white" onClick={() => setPhoto(null)}>
                <RotateCcw className="size-4" /> Repetir
              </button>
              <button type="button" className="btn btn-primary whitespace-nowrap" onClick={() => onPhoto(photo.file)}>
                Usar la foto
              </button>
            </>
          ) : (
            <>
              <button type="button" className={round} aria-label="Cerrar la cámara" onClick={onClose}>
                <X className="size-5" />
              </button>
              <button
                type="button"
                aria-label="Hacer foto"
                className="grid size-16 place-items-center rounded-full border-4 border-white bg-white/20 text-white disabled:opacity-40"
                disabled={!!error || !ready}
                onClick={() => void shoot()}
              >
                <Camera className="size-6" />
              </button>
              {torch !== null ? (
                <button type="button" className={`${round} ${torch ? "bg-yellow-300 text-black" : ""}`} aria-label={torch ? "Apagar la linterna" : "Encender la linterna"} aria-pressed={torch} onClick={() => void toggleTorch()}>
                  <Flashlight className="size-5" />
                </button>
              ) : null}
              <button
                type="button"
                className={round}
                aria-label="Cambiar de cámara"
                disabled={!canFlip}
                onClick={flip}
              >
                <SwitchCamera className="size-5" />
              </button>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
