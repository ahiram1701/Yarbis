import { Loader2, Wifi } from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";

/**
 * Aviso discreto cuando se pierde el canal con el motor (p. ej. el PC se durmio o el movil
 * cambio de red). Espera un momento antes de mostrarse, para no parpadear en cortes breves,
 * y confirma «Conectado» unos segundos al volver.
 */
export function ConnectionBanner({ api }: { api: ApiClient }) {
  const [state, setState] = useState<"ok" | "lost" | "back">("ok");
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let shown = false;
    const off = api.onConnection((connected) => {
      clearTimeout(timer);
      if (!connected) {
        timer = setTimeout(() => {
          shown = true;
          setState("lost");
        }, 2000);
      } else if (shown) {
        shown = false;
        setState("back");
        timer = setTimeout(() => setState("ok"), 2500);
      }
    });
    return () => {
      clearTimeout(timer);
      off();
    };
  }, [api]);
  if (state === "ok") return null;
  return (
    <div
      role="status"
      data-testid="connection-banner"
      className="toast-in fixed left-1/2 top-[calc(env(safe-area-inset-top,0px)+0.5rem)] z-50 flex -translate-x-1/2 items-center gap-2 rounded-full border border-border bg-panel px-3 py-1.5 text-xs shadow-lg"
    >
      {state === "lost" ? (
        <>
          <Loader2 className="size-3.5 animate-spin text-warn" /> Reconectando…
        </>
      ) : (
        <>
          <Wifi className="size-3.5 text-ok" /> Conectado de nuevo
        </>
      )}
    </div>
  );
}
