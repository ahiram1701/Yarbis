import { type CSSProperties, type ReactElement, useEffect, useMemo, useRef, useState } from "react";
import { useAppearance } from "../hooks/useAppearance";
import { isHolo } from "../lib/appearance";
import { orbColors } from "../lib/app-icon";
import { orbDataUrl } from "../lib/orb";
import { LiveAvatar, liveStyleOf } from "./LiveAvatar";

/**
 * Avatar del asistente: imagen, emoji o el logo de Yarbis.
 *
 * Con `live`, Yarbis se ve "vivo": respira en reposo, late mientras piensa (`thinking`)
 * y destella un momento al terminar. Las animaciones son CSS (index.css, clase .orb) y
 * se apagan o suavizan en Ajustes → Apariencia → Animaciones.
 */
export function Avatar({
  size = 24,
  className = "",
  live = false,
  thinking = false,
  speaking = false,
}: {
  size?: number;
  className?: string;
  live?: boolean;
  thinking?: boolean;
  /** Escribiendo la respuesta (el avatar vivo «habla»). */
  speaking?: boolean;
}) {
  const look = useAppearance();
  const { assistant_avatar: avatar, assistant_name: name } = look;
  const state = useOrbState(live, thinking, speaking);
  const holo = isHolo(look);
  const liveStyle = liveStyleOf(avatar);
  // El logo (orbe) toma tu color de acento y llena toda la cara (sin su cuadro del icono).
  const logo = useMemo(() => orbDataUrl(Math.max(size, 16), orbColors("accent", look), { full: true }), [size, look]);
  const box = { width: size, height: size };
  let inner: ReactElement;
  let extra: CSSProperties = {};
  let kind = "logo";
  if (liveStyle) {
    kind = "live";
    inner = <LiveAvatar style={liveStyle} size={size} state={state ?? "idle"} />;
  } else if (avatar.startsWith("data:image/")) {
    kind = "image";
    inner = <img src={avatar} alt="" />;
  } else if (avatar) {
    kind = "emoji";
    extra = { fontSize: size * (look.avatar_bg ? 0.58 : 0.7), ...(look.avatar_bg ? { background: look.avatar_bg } : {}) };
    inner = <span>{avatar}</span>;
  } else {
    inner = <img src={logo} alt="" data-testid="orb-logo" />;
  }
  const face = (
    <span
      aria-hidden
      data-state={state}
      data-avatar={kind}
      title={kind === "emoji" ? name : undefined}
      style={{ ...box, ...extra }}
      className={`orb avatar-face ${kind === "live" ? "avatar-live" : ""} ${holo ? "" : className}`}
    >
      {inner}
    </span>
  );
  if (!isHolo(look)) return face;
  // Tema Holograma: anillos HUD que giran alrededor (por fuera de la caja, sin moverla).
  return (
    <span className={`hud-orb relative inline-grid shrink-0 place-items-center ${className}`} style={size >= 40 ? { ...box, marginBlock: size * 0.3 } : box} data-state={state} aria-hidden>
      <HudRings detailed={size >= 40} />
      {face}
    </span>
  );
}

/** Anillos segmentados del orbe HUD (las animaciones estan en index.css, .hud-orb). */
function HudRings({ detailed }: { detailed: boolean }) {
  const ticks = detailed ? Array.from({ length: 36 }, (_, i) => i * 10) : [];
  return (
    <svg className="hud-rings" viewBox="-50 -50 100 100" aria-hidden data-testid="hud-rings">
      <g className="hud-ring hud-ring-a">
        <circle r="46" pathLength="100" strokeDasharray="18 7 4 7" />
      </g>
      {detailed && (
        <>
          <g className="hud-ring hud-ring-b">
            <circle r="40" pathLength="100" strokeDasharray="30 5 2 5 10 5" />
          </g>
          <g className="hud-ring hud-ring-c">
            {ticks.map((deg) => (
              <line key={deg} x1="0" y1={deg % 30 === 0 ? -49.5 : -48.5} x2="0" y2="-47" transform={`rotate(${deg})`} />
            ))}
          </g>
          <circle className="hud-load" r="36" pathLength="100" strokeDasharray="22 78" />
        </>
      )}
      <circle className="hud-flash" r="34" />
    </svg>
  );
}

function useOrbState(live: boolean, thinking: boolean, speaking = false): "idle" | "thinking" | "speaking" | "done" | undefined {
  const [done, setDone] = useState(false);
  const was = useRef(thinking);
  useEffect(() => {
    if (was.current && !thinking) {
      setDone(true);
      const t = setTimeout(() => setDone(false), 800);
      was.current = thinking;
      return () => clearTimeout(t);
    }
    was.current = thinking;
  }, [thinking]);
  if (thinking && speaking) return "speaking";
  if (thinking) return "thinking";
  if (done) return "done";
  return live ? "idle" : undefined;
}
