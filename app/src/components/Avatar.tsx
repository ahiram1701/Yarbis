import { useMemo } from "react";
import { useAppearance } from "../hooks/useAppearance";
import { orbColors } from "../lib/app-icon";
import { orbDataUrl } from "../lib/orb";

/** Avatar del asistente: imagen, emoji o el logo de Yarbis. */
export function Avatar({ size = 24, className = "" }: { size?: number; className?: string }) {
  const look = useAppearance();
  const { assistant_avatar: avatar, assistant_name: name } = look;
  // El logo (orbe) toma tu color de acento.
  const logo = useMemo(() => orbDataUrl(Math.max(size, 16), orbColors("accent", look)), [size, look]);
  const box = { width: size, height: size };
  if (avatar.startsWith("data:image/")) {
    return <img src={avatar} alt="" aria-hidden style={box} className={`shrink-0 rounded-full object-cover ${className}`} />;
  }
  if (avatar) {
    return (
      <span aria-hidden style={{ ...box, fontSize: size * 0.7 }} className={`grid shrink-0 place-items-center leading-none ${className}`} title={name}>
        {avatar}
      </span>
    );
  }
  return <img src={logo} alt="" aria-hidden style={box} className={`shrink-0 ${className}`} data-testid="orb-logo" />;
}
