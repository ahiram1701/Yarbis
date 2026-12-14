import { useEffect, useMemo, useRef, useState } from "react";
import { useAppearance } from "../hooks/useAppearance";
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
  if (avatar.startsWith("data:image/")) {
    return <img src={avatar} alt="" {...common} className={`orb shrink-0 object-cover ${className}`} />;
  }
  if (avatar) {
    return (
      <span {...common} style={{ ...box, fontSize: size * 0.7 }} className={`orb grid shrink-0 place-items-center leading-none ${className}`} title={name}>
        {avatar}
      </span>
    );
  }
  return <img src={logo} alt="" {...common} className={`orb shrink-0 ${className}`} data-testid="orb-logo" />;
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
