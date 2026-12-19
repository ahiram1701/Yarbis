import { useEffect, useRef } from "react";
import { Avatar } from "./Avatar";

export type VoiceState = "idle" | "listening" | "thinking" | "speaking" | "off";

/**
 * Tu avatar en el modo voz (imagen, emoji, logo o avatar vivo), con un halo que crece con
 * tu voz, late con la de Yarbis y un anillo que gira mientras piensa. El avatar en si no
 * gira (una foto girando se ve mal): solo escala un poco. Se anima con rAF escribiendo
 * estilos, sin re-render.
 */
export function VoiceAvatar({ state, micLevel, speakerLevel, size = 184 }: { state: VoiceState; micLevel: number; speakerLevel: () => number; size?: number }) {
  const face = useRef<HTMLDivElement>(null);
  const halo = useRef<HTMLDivElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const live = useRef({ state, micLevel, speakerLevel });
  live.current = { state, micLevel, speakerLevel };

  useEffect(() => {
    let raf = 0;
    let smooth = 0;
    const reduce = document.documentElement.dataset.animations === "off";
    const tick = (now: number) => {
      const { state: s, micLevel: mic, speakerLevel: spk } = live.current;
      const t = now / 1000;
      let target = 0;
      if (s === "listening") target = Math.min(1, mic * 1.6);
      else if (s === "speaking") target = spk();
      smooth += (target - smooth) * 0.25;
      const breathe = s === "listening" ? Math.sin(t * 1.4) * 0.02 : 0;
      if (face.current) face.current.style.transform = `scale(${(reduce ? 1 : 1 + breathe + smooth * 0.12).toFixed(3)})`;
      if (halo.current) {
        halo.current.style.opacity = String(s === "off" ? 0 : 0.3 + smooth * 0.7);
        halo.current.style.transform = `scale(${(1.08 + smooth * 0.4).toFixed(3)})`;
      }
      if (ring.current) {
        ring.current.style.opacity = s === "thinking" ? "1" : "0";
        ring.current.style.transform = `rotate(${reduce ? 0 : (t * 120) % 360}deg)`;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} data-voice-state={state} data-testid="voice-avatar" aria-hidden="true">
      <div
        ref={halo}
        className="absolute inset-0 rounded-full blur-2xl"
        style={{ background: "radial-gradient(circle, color-mix(in srgb, var(--color-accent) 70%, transparent), transparent 70%)" }}
      />
      <div
        ref={ring}
        className="voice-ring absolute -inset-2 rounded-full opacity-0 transition-opacity duration-300"
        style={{
          background: "conic-gradient(from 0deg, var(--color-accent), transparent 40%, transparent 60%, var(--color-accent))",
          mask: "radial-gradient(farthest-side, transparent calc(100% - 4px), #000 calc(100% - 3px))",
          WebkitMask: "radial-gradient(farthest-side, transparent calc(100% - 4px), #000 calc(100% - 3px))",
        }}
      />
      <div ref={face} className={`voice-face relative grid place-items-center transition-[filter,opacity] ${state === "off" ? "opacity-40 grayscale" : ""}`}>
        {/* Ocupa ~86 %: deja sitio al anillo y al halo sin salirse de la caja. */}
        <Avatar size={Math.round(size * 0.86)} live thinking={state === "thinking" || state === "speaking"} speaking={state === "speaking"} />
      </div>
    </div>
  );
}
