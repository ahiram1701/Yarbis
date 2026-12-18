import { useEffect, useRef } from "react";

export type OrbState = "idle" | "listening" | "thinking" | "speaking" | "off";

/**
 * Orbe del modo voz: respira mientras escucha, crece con tu voz, gira mientras piensa
 * y late con la voz de Yarbis. Se anima con rAF escribiendo estilos (sin re-render).
 */
export function VoiceOrb({ state, micLevel, speakerLevel, size = 184 }: { state: OrbState; micLevel: number; speakerLevel: () => number; size?: number }) {
  const core = useRef<HTMLDivElement>(null);
  const halo = useRef<HTMLDivElement>(null);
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
      const breathe = s === "listening" ? Math.sin(t * 1.4) * 0.025 : 0;
      const scale = reduce ? 1 : 1 + breathe + smooth * 0.22;
      if (core.current) {
        core.current.style.transform = `scale(${scale.toFixed(3)}) rotate(${s === "thinking" && !reduce ? (t * 90) % 360 : 0}deg)`;
      }
      if (halo.current) {
        halo.current.style.opacity = String(s === "off" ? 0 : 0.35 + smooth * 0.65);
        halo.current.style.transform = `scale(${(1.05 + smooth * 0.35).toFixed(3)})`;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} data-orb-state={state} aria-hidden="true">
      <div
        ref={halo}
        className="absolute inset-0 rounded-full blur-2xl transition-opacity"
        style={{ background: "radial-gradient(circle, color-mix(in srgb, var(--color-accent) 70%, transparent), transparent 70%)" }}
      />
      <div
        ref={core}
        className={`relative size-full rounded-full ${state === "off" ? "opacity-40 grayscale" : ""}`}
        style={{
          background:
            state === "thinking"
              ? "conic-gradient(from 0deg, var(--color-accent), color-mix(in srgb, var(--color-accent) 25%, transparent), var(--color-accent))"
              : "radial-gradient(circle at 35% 30%, color-mix(in srgb, white 55%, var(--color-accent)), var(--color-accent) 45%, color-mix(in srgb, var(--color-accent) 40%, black) 100%)",
          boxShadow: "0 0 40px -6px var(--color-accent), inset 0 -12px 30px -10px rgb(0 0 0 / 0.45)",
        }}
      >
        <div className="absolute inset-[18%] rounded-full bg-[radial-gradient(circle_at_40%_35%,rgb(255_255_255/0.45),transparent_60%)]" />
      </div>
    </div>
  );
}
