import { Camera, SwitchCamera, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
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

/** Visor de la cámara: hacer una foto y adjuntarla al mensaje. */
export function CameraCapture({ onPhoto, onClose }: { onPhoto: (file: File) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [facing, setFacing] = useState<"user" | "environment">("user");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let gone = false;
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 } }, audio: false })
      .then((s) => {
        if (gone) return s.getTracks().forEach((t) => t.stop());
        stream = s;
        if (video.current) {
          video.current.srcObject = s;
          void video.current.play();
        }
      })
      .catch((e: unknown) => setError(e instanceof Error && e.name === "NotAllowedError" ? "No hay permiso para usar la cámara." : `No pude abrir la cámara: ${String(e)}`));
    return () => {
      gone = true;
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [facing]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const shoot = async () => {
    if (!video.current?.videoWidth) return;
    try {
      onPhoto(await grabFrame(video.current));
    } catch (e) {
      setError(String(e));
    }
  };

  // En el body: dentro del cuadro de mensaje (con su filtro de cristal) 'fixed' no cubre la pantalla.
  return createPortal(
    <div role="dialog" aria-label="Cámara" className="fixed inset-0 z-50 grid place-items-center bg-black/80 p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]">
      <div className="flex w-full max-w-xl flex-col gap-3 rounded-xl border border-border bg-panel p-3 shadow-xl">
        {error ? (
          <p className="p-6 text-center text-sm text-danger">{error}</p>
        ) : (
          <video ref={video} autoPlay playsInline muted className="aspect-video w-full rounded-lg bg-black object-contain" />
        )}
        <div className="flex items-center justify-between">
          <button type="button" className="btn-icon" aria-label="Cerrar la cámara" onClick={onClose}>
            <X className="size-4" />
          </button>
          <button type="button" className="btn btn-primary" disabled={!!error} onClick={() => void shoot()}>
            <Camera className="size-4" /> Hacer foto
          </button>
          <button
            type="button"
            className="btn-icon"
            aria-label="Cambiar de cámara"
            onClick={() => setFacing((f) => (f === "user" ? "environment" : "user"))}
          >
            <SwitchCamera className="size-4" />
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
