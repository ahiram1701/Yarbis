import { useEffect, useState } from "react";
import { useAppearance } from "../hooks/useAppearance";
import { isHolo } from "../lib/appearance";
import { feedback } from "../lib/sounds";

const SEEN_KEY = "yarbis.boot-seen";
const DURATION_MS = 2100;

/**
 * Arranque cinematico del tema Holograma: anillos que se dibujan, unas lineas de estado
 * y un desvanecido (~2 s). Una vez por sesion; se salta con un toque o una tecla. No se
 * muestra con animaciones apagadas ni con «Animación de arranque» desactivada.
 */
export function BootSequence() {
  const look = useAppearance();
  const enabled = isHolo(look) && look.boot_animation && look.animations !== "off";
  const [show, setShow] = useState(() => enabled && !sessionStorage.getItem(SEEN_KEY));

  useEffect(() => {
    if (!show) return;
    sessionStorage.setItem(SEEN_KEY, "1");
    feedback("boot");
    const done = setTimeout(() => setShow(false), DURATION_MS);
    const skip = () => setShow(false);
    window.addEventListener("keydown", skip);
    return () => {
      clearTimeout(done);
      window.removeEventListener("keydown", skip);
    };
  }, [show]);

  if (!show) return null;
  const lines = ["Iniciando núcleo", "Enlace con el motor", `${look.assistant_name} en línea`];
  return (
    <div className="boot" role="status" aria-label={`${look.assistant_name} iniciando`} data-testid="boot-sequence" onPointerDown={() => setShow(false)}>
      <div className="flex flex-col items-center">
        <div className="boot-core">
          <svg viewBox="-50 -50 100 100" aria-hidden>
            <circle r="46" pathLength="100" strokeDasharray="100" strokeWidth="1.5" />
            <circle r="38" pathLength="100" strokeDasharray="100" strokeWidth="1" />
            <circle r="30" pathLength="100" strokeDasharray="100" strokeWidth="2" />
            <circle className="boot-dot" r="9" />
          </svg>
        </div>
        <div className="boot-lines">
          {lines.map((line, i) => (
            <p key={line} style={{ animationDelay: `${0.35 + i * 0.4}s` }}>
              {i === lines.length - 1 ? `▸ ${line}` : `${line}…`}
            </p>
          ))}
        </div>
      </div>
    </div>
  );
}
