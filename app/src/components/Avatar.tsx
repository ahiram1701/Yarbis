import { useAppearance } from "../hooks/useAppearance";

/** Avatar del asistente: imagen, emoji o el logo de Yarbis. */
export function Avatar({ size = 24, className = "" }: { size?: number; className?: string }) {
  const { assistant_avatar: avatar, assistant_name: name } = useAppearance();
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
  return <img src="/icons/icon-256.png" alt="" aria-hidden style={box} className={`shrink-0 rounded-md ${className}`} />;
}
