import { useId } from "react";

export const LIVE_STYLES = ["nucleo", "ondas", "particulas", "anillos"] as const;
export type LiveStyle = (typeof LIVE_STYLES)[number];
export type LiveState = "idle" | "thinking" | "speaking" | "done";

export const LIVE_LABELS: Record<LiveStyle, string> = {
  nucleo: "Núcleo",
  ondas: "Ondas",
  particulas: "Partículas",
  anillos: "Anillos",
};

/** "live:ondas" -> "ondas"; cualquier otra cosa -> null. */
export function liveStyleOf(avatar: string): LiveStyle | null {
  if (!avatar.startsWith("live:")) return null;
  const style = avatar.slice(5);
  return (LIVE_STYLES as readonly string[]).includes(style) ? (style as LiveStyle) : null;
}

/** Por debajo de este lado (px) se dibuja una version con menos elementos. */
export const LIVE_SMALL_PX = 28;

/**
 * Avatar animado «vivo»: un nucleo de energia en SVG (nitido a cualquier tamaño y barato:
 * las animaciones son CSS, index.css `.live-*`). Llena toda la caja; la forma (circulo,
 * redondeado, cuadrado) la recorta el contenedor de Avatar.
 *
 * Estados: idle (respira), thinking (se acelera y contrae), speaking (pulso al escribir la
 * respuesta; en Ondas, barras de ecualizador) y done (destello breve).
 */
export function LiveAvatar({ style, size, state = "idle" }: { style: LiveStyle; size: number; state?: LiveState }) {
  const id = useId().replace(/:/g, "");
  const small = size < LIVE_SMALL_PX;
  return (
    <svg
      className="live-avatar"
      data-live={style}
      data-state={state}
      data-small={small || undefined}
      viewBox="-50 -50 100 100"
      width={size}
      height={size}
      aria-hidden
      data-testid="live-avatar"
    >
      <defs>
        {/* En pequeño el fondo es mas claro: si no, se pierde sobre barras oscuras. */}
        <radialGradient id={`bg${id}`} r="75%">
          <stop offset="0%" style={{ stopColor: `color-mix(in srgb, var(--color-accent) ${small ? 55 : 30}%, #03070c)` }} />
          <stop offset="100%" style={{ stopColor: `color-mix(in srgb, var(--color-accent) ${small ? 28 : 0}%, #03070c)` }} />
        </radialGradient>
        <radialGradient id={`glow${id}`}>
          <stop offset="0%" style={{ stopColor: "var(--color-accent)", stopOpacity: 0.9 }} />
          <stop offset="55%" style={{ stopColor: "var(--color-accent)", stopOpacity: 0.25 }} />
          <stop offset="100%" style={{ stopColor: "var(--color-accent)", stopOpacity: 0 }} />
        </radialGradient>
        <radialGradient id={`core${id}`}>
          <stop offset="0%" style={{ stopColor: "#ffffff" }} />
          <stop offset="60%" style={{ stopColor: "color-mix(in srgb, var(--color-accent) 55%, #ffffff)" }} />
          <stop offset="100%" style={{ stopColor: "var(--color-accent)" }} />
        </radialGradient>
      </defs>
      <rect x="-50" y="-50" width="100" height="100" fill={`url(#bg${id})`} />
      <circle className="live-glow" r="34" fill={`url(#glow${id})`} />
      {style === "nucleo" && <Nucleo id={id} small={small} />}
      {style === "ondas" && <Ondas id={id} small={small} />}
      {style === "particulas" && <Particulas id={id} small={small} />}
      {style === "anillos" && <Anillos id={id} small={small} />}
    </svg>
  );
}

function Core({ id, r }: { id: string; r: number }) {
  return <circle className="live-core" r={r} fill={`url(#core${id})`} />;
}

function Nucleo({ id, small }: { id: string; small: boolean }) {
  return (
    <>
      <g className="live-spin">
        <circle r="33" className="live-stroke" strokeWidth={small ? 7 : 3} strokeDasharray="90 120" pathLength="210" />
      </g>
      {!small && (
        <g className="live-spin live-spin-rev">
          <circle r="25" className="live-stroke live-faint" strokeWidth="2" strokeDasharray="18 12" pathLength="150" />
        </g>
      )}
      <Core id={id} r={small ? 20 : 14} />
    </>
  );
}

// Desfase y ritmo distintos por barra: parece voz, no una escalera.
const EQ_DELAYS = [-0.2, -0.55, 0, -0.35, -0.7];
const EQ_SPEEDS = [0.52, 0.38, 0.46, 0.34, 0.5];

function Ondas({ id, small }: { id: string; small: boolean }) {
  const bars = [-16, -8, 0, 8, 16];
  return (
    <>
      <g className="live-waves">
        {(small ? [0, 1] : [0, 1, 2]).map((i) => (
          <circle key={i} className="live-wave live-stroke" r="14" strokeWidth={small ? 6 : 2.5} style={{ animationDelay: `calc(${i} * var(--live-wave-gap, 1s))` }} />
        ))}
      </g>
      <Core id={id} r={small ? 19 : 12} />
      <g className="live-bars">
        {bars.map((x, i) => (
          <rect key={x} className="live-bar" x={x - 2.6} y="-14" width="5.2" height="28" rx="2.6" style={{ animationDelay: `${EQ_DELAYS[i]}s`, animationDuration: `${EQ_SPEEDS[i]}s` }} />
        ))}
      </g>
    </>
  );
}

const ORBITS = [
  { r: 20, n: 2, size: 3.2, k: 1 },
  { r: 30, n: 3, size: 2.6, k: 1.5 },
  { r: 40, n: 4, size: 2, k: 2.2 },
];

function Particulas({ id, small }: { id: string; small: boolean }) {
  const orbits = small ? [{ r: 32, n: 3, size: 8, k: 1.2 }] : ORBITS;
  return (
    <>
      {orbits.map((o, i) => (
        <g key={o.r} className={`live-orbit ${i % 2 ? "live-spin-rev" : ""}`} style={{ ["--live-k" as string]: o.k }}>
          {!small && <circle r={o.r} className="live-stroke live-faint" strokeWidth="0.6" />}
          {Array.from({ length: o.n }, (_, j) => {
            const a = (j / o.n) * Math.PI * 2 + i;
            return <circle key={j} className="live-dot" cx={Math.cos(a) * o.r} cy={Math.sin(a) * o.r} r={o.size} />;
          })}
        </g>
      ))}
      <Core id={id} r={small ? 18 : 10} />
    </>
  );
}

const GYRO = [-35, 35, 90];

function Anillos({ id, small }: { id: string; small: boolean }) {
  return (
    <>
      {(small ? GYRO.slice(0, 2) : GYRO).map((deg, i) => (
        <g key={deg} transform={`rotate(${deg})`}>
          <g className="live-gyro" style={{ animationDelay: `${i * -1.3}s` }}>
            <ellipse rx="36" ry="36" className="live-stroke" strokeWidth={small ? 6 : 2.4} />
            {!small && <circle cx="36" r="3" className="live-dot" />}
          </g>
        </g>
      ))}
      <Core id={id} r={small ? 18 : 11} />
    </>
  );
}
