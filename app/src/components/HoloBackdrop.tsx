import { useEffect, useRef } from "react";
import { useAppearance } from "../hooks/useAppearance";
import { isHolo } from "../lib/appearance";
import { onTilt } from "../lib/motion";

/**
 * Fondo animado del tema Holograma: rejilla en perspectiva y lineas de escaneo (CSS) y,
 * en un <canvas>, nodos que flotan y se enlazan como una red, con un barrido de radar.
 *
 * Cuida la bateria: ~30 fps, menos nodos en pantallas pequenas, se pausa con la pestana
 * oculta y queda quieto (un solo fotograma) con animaciones apagadas o reducir movimiento.
 */
export function HoloBackdrop() {
  const look = useAppearance();
  const box = useRef<HTMLDivElement>(null);
  const holo = isHolo(look);
  const moving = holo && look.holo_motion && look.animations !== "off";

  // Paralaje: al inclinar el celular, las capas se desplazan a distinta profundidad.
  useEffect(() => {
    if (!moving) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    return onTilt((x, y) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        box.current?.style.setProperty("--tilt-x", x.toFixed(3));
        box.current?.style.setProperty("--tilt-y", y.toFixed(3));
      });
    });
  }, [moving]);

  if (!holo) return null;
  return (
    <div ref={box} className="holo-backdrop" aria-hidden data-testid="holo-backdrop">
      <div className="holo-grid" />
      <NetworkCanvas animations={look.animations} intensity={look.holo_intensity} />
      <div className="holo-scan" />
    </div>
  );
}

/** Cuantos nodos y cuanto brillo segun la intensidad elegida. */
export const INTENSITY = {
  baja: { nodes: 0.5, alpha: 0.6, sweep: 0.6 },
  media: { nodes: 1, alpha: 1, sweep: 1 },
  alta: { nodes: 1.5, alpha: 1.35, sweep: 1.4 },
} as const;

interface Node {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
}

function NetworkCanvas({ animations, intensity }: { animations: "full" | "subtle" | "off"; intensity: keyof typeof INTENSITY }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const still = animations === "off" || reduced;
    const level = INTENSITY[intensity] ?? INTENSITY.media;
    const speed = (animations === "subtle" ? 0.35 : 1) * level.sweep;
    let width = 0;
    let height = 0;
    let nodes: Node[] = [];
    let frame = 0;
    let last = 0;
    let sweep = 0;

    const accent = () => getComputedStyle(document.documentElement).getPropertyValue("--color-accent").trim() || "#3ee6ff";

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = Math.round(Math.min(70, Math.max(18, (width * height) / 22000)) * level.nodes);
      nodes = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * 0.25,
        vy: (Math.random() - 0.5) * 0.25,
        r: Math.random() * 1.4 + 0.6,
      }));
    };

    const draw = (dt: number) => {
      const color = accent();
      ctx.clearRect(0, 0, width, height);
      const link = Math.min(150, Math.max(90, width / 9));
      for (const n of nodes) {
        n.x += n.vx * dt * speed;
        n.y += n.vy * dt * speed;
        if (n.x < -10) n.x = width + 10;
        if (n.x > width + 10) n.x = -10;
        if (n.y < -10) n.y = height + 10;
        if (n.y > height + 10) n.y = -10;
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = 0.6;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i]!;
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j]!;
          const d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < link) {
            ctx.globalAlpha = Math.min(1, (1 - d / link) * 0.22 * level.alpha);
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }
      ctx.fillStyle = color;
      for (const n of nodes) {
        ctx.globalAlpha = Math.min(1, 0.55 * level.alpha);
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fill();
      }
      // Barrido de radar desde la esquina superior derecha.
      const cx = width * 0.82;
      const cy = height * 0.18;
      const radius = Math.max(width, height) * 0.45;
      if (typeof ctx.createConicGradient === "function") {
        const g = ctx.createConicGradient(sweep, cx, cy);
        g.addColorStop(0, "transparent");
        g.addColorStop(0.9, "transparent");
        g.addColorStop(1, color);
        ctx.globalAlpha = 0.07;
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(cx, cy, radius, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 0.12;
      ctx.lineWidth = 0.8;
      for (const k of [0.35, 0.65, 1]) {
        ctx.beginPath();
        ctx.arc(cx, cy, radius * k, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      sweep = (sweep + 0.012 * dt * speed) % (Math.PI * 2);
    };

    const loop = (t: number) => {
      frame = requestAnimationFrame(loop);
      if (document.hidden) return;
      const elapsed = t - last;
      if (elapsed < 33) return; // ~30 fps
      last = t;
      draw(Math.min(elapsed / 16.7, 4));
    };

    resize();
    draw(1);
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(() => (resize(), draw(1))) : null;
    observer?.observe(canvas);
    if (!still) frame = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [animations, intensity]);

  return <canvas ref={ref} />;
}
