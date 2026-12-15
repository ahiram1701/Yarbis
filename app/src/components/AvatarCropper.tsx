import { Minus, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { loadImage } from "../lib/images";

const VIEW = 240; // lado del recuadro de recorte en pantalla (px)

/** Encaje inicial y limites: con zoom 1 la imagen cubre justo el recuadro. */
export function coverScale(width: number, height: number, view = VIEW): number {
  return view / Math.min(width, height);
}

/** Mantiene la imagen cubriendo el recuadro (sin huecos) al arrastrar o hacer zoom. */
export function clampOffset(offset: number, drawn: number, view = VIEW): number {
  const max = (drawn - view) / 2;
  return Math.max(-max, Math.min(max, offset));
}

/**
 * Recortar la foto del avatar: arrastrar para encuadrar y zoom con el control, la rueda o
 * pellizcando. Exporta un cuadrado de `px`×`px` (WebP, o PNG si el navegador no sabe).
 */
export function AvatarCropper({
  file,
  px,
  onDone,
  onCancel,
}: {
  file: File;
  px: number;
  onDone: (dataUrl: string) => void;
  onCancel: () => void;
}) {
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pos, setPos] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null);
  const pinch = useRef<{ dist: number; zoom: number } | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());

  useEffect(() => {
    const url = URL.createObjectURL(file);
    let alive = true;
    loadImage(url).then((img) => alive && setImage(img), () => onCancel());
    return () => {
      alive = false;
      URL.revokeObjectURL(url);
    };
  }, [file, onCancel]);

  const base = image ? coverScale(image.naturalWidth, image.naturalHeight) : 1;
  const w = (image?.naturalWidth ?? VIEW) * base * zoom;
  const h = (image?.naturalHeight ?? VIEW) * base * zoom;
  const clamp = (p: { x: number; y: number }, z = zoom) => {
    const iw = (image?.naturalWidth ?? VIEW) * base * z;
    const ih = (image?.naturalHeight ?? VIEW) * base * z;
    return { x: clampOffset(p.x, iw), y: clampOffset(p.y, ih) };
  };
  const setZoomClamped = (z: number) => {
    const next = Math.max(1, Math.min(4, z));
    setZoom(next);
    setPos((p) => clamp(p, next));
  };

  const save = () => {
    if (!image) return;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = px;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const k = px / VIEW;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(image, (VIEW / 2 + pos.x - w / 2) * k, (VIEW / 2 + pos.y - h / 2) * k, w * k, h * k);
    const out = canvas.toDataURL("image/webp", 0.88);
    onDone(out.startsWith("data:image/webp") ? out : canvas.toDataURL("image/png"));
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" role="dialog" aria-modal aria-label="Recortar avatar" onKeyDown={(e) => e.key === "Escape" && onCancel()}>
      <div className="w-full max-w-sm rounded-2xl border border-border bg-panel p-4 shadow-2xl">
        <h2 className="mb-3 font-medium">Encuadra tu avatar</h2>
        <div
          className="relative mx-auto touch-none select-none overflow-hidden rounded-[var(--avatar-radius)] bg-hover"
          style={{ width: VIEW, height: VIEW, cursor: drag.current ? "grabbing" : "grab" }}
          data-testid="avatar-crop"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
            if (pointers.current.size === 2) {
              const [a, b] = [...pointers.current.values()];
              pinch.current = { dist: Math.hypot(a!.x - b!.x, a!.y - b!.y), zoom };
              drag.current = null;
            } else drag.current = { x: e.clientX, y: e.clientY, px: pos.x, py: pos.y };
          }}
          onPointerMove={(e) => {
            if (!pointers.current.has(e.pointerId)) return;
            pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
            if (pinch.current && pointers.current.size === 2) {
              const [a, b] = [...pointers.current.values()];
              setZoomClamped(pinch.current.zoom * (Math.hypot(a!.x - b!.x, a!.y - b!.y) / pinch.current.dist));
            } else if (drag.current) {
              const d = drag.current;
              setPos(clamp({ x: d.px + e.clientX - d.x, y: d.py + e.clientY - d.y }));
            }
          }}
          onPointerUp={(e) => {
            pointers.current.delete(e.pointerId);
            if (pointers.current.size < 2) pinch.current = null;
            drag.current = null;
          }}
          onWheel={(e) => setZoomClamped(zoom * (e.deltaY < 0 ? 1.08 : 1 / 1.08))}
        >
          {image && (
            <img
              src={image.src}
              alt=""
              draggable={false}
              className="pointer-events-none absolute max-w-none"
              style={{ width: w, height: h, left: VIEW / 2 + pos.x - w / 2, top: VIEW / 2 + pos.y - h / 2 }}
            />
          )}
        </div>
        <div className="mt-4 flex items-center gap-2">
          <button type="button" aria-label="Alejar" className="btn-icon" onClick={() => setZoomClamped(zoom / 1.2)}>
            <Minus className="size-4" />
          </button>
          <input
            type="range"
            aria-label="Zoom"
            min={1}
            max={4}
            step={0.01}
            value={zoom}
            className="flex-1 accent-[var(--color-accent)]"
            onChange={(e) => setZoomClamped(Number(e.target.value))}
          />
          <button type="button" aria-label="Acercar" className="btn-icon" onClick={() => setZoomClamped(zoom * 1.2)}>
            <Plus className="size-4" />
          </button>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className="btn" onClick={onCancel}>
            Cancelar
          </button>
          <button type="button" className="btn-primary" disabled={!image} onClick={save}>
            Usar
          </button>
        </div>
      </div>
    </div>
  );
}
