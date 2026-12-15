import { type ReactElement, useEffect, useMemo, useRef, useState } from "react";
import { useAppearance } from "../hooks/useAppearance";
import { isHolo } from "../lib/appearance";
import { orbColors } from "../lib/app-icon";
import { orbDataUrl } from "../lib/orb";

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
}: {
  size?: number;
  className?: string;
  live?: boolean;
  thinking?: boolean;
}) {
  const look = useAppearance();
  const { assistant_avatar: avatar, assistant_name: name } = look;
  const state = useOrbState(live, thinking);
  // El logo (orbe) toma tu color de acento.
  const logo = useMemo(() => orbDataUrl(Math.max(size, 16), orbColors("accent", look)), [size, look]);
  const box = { width: size, height: size };
  const common = { "aria-hidden": true, "data-state": state, style: box } as const;
  let face: ReactElement;
  if (avatar.startsWith("data:image/")) {
    face = <img src={avatar} alt="" {...common} className={`orb shrink-0 object-cover ${isHolo(look) ? "" : className}`} />;
  } else if (avatar) {
    face = (
      <span
        {...common}
        style={{ ...box, fontSize: size * (look.avatar_bg ? 0.58 : 0.7), ...(look.avatar_bg ? { background: look.avatar_bg, borderRadius: "var(--avatar-radius)" } : {}) }}
        className={`orb grid shrink-0 place-items-center leading-none ${isHolo(look) ? "" : className}`}
        title={name}
      >
        {avatar}
      </span>
    );
  } else {
    face = <img src={logo} alt="" {...common} className={`orb shrink-0 ${isHolo(look) ? "" : className}`} data-testid="orb-logo" />;
  }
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

function useOrbState(live: boolean, thinking: boolean): "idle" | "thinking" | "done" | undefined {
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
  if (thinking) return "thinking";
  if (done) return "done";
  return live ? "idle" : undefined;
}
