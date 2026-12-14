import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { useEffect, useState } from "react";
import { dismissToast, onToasts, type Toast } from "../lib/toast";

const ICONS = { info: Info, success: CircleCheck, error: CircleAlert };
const TONE = { info: "text-accent", success: "text-ok", error: "text-danger" };

/** Pila de toasts abajo (centrada en movil, a la derecha en escritorio). */
export function Toaster() {
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => onToasts(setItems), []);
  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed inset-x-3 bottom-20 z-[60] flex flex-col items-center gap-2 md:inset-x-auto md:bottom-4 md:right-4 md:items-end"
    >
      {items.map((t) => {
        const Icon = ICONS[t.kind];
        return (
          <div
            key={t.id}
            role={t.kind === "error" ? "alert" : "status"}
            className="toast-in pointer-events-auto flex w-full max-w-sm items-start gap-2 rounded-xl border border-border bg-panel px-3 py-2.5 text-sm shadow-lg"
          >
            <Icon className={`mt-0.5 size-4 shrink-0 ${TONE[t.kind]}`} />
            <span className="min-w-0 flex-1 break-words">{t.text}</span>
            {t.action && (
              <button
                type="button"
                className="shrink-0 font-medium text-accent hover:underline"
                onClick={() => {
                  t.action?.run();
                  dismissToast(t.id);
                }}
              >
                {t.action.label}
              </button>
            )}
            <button type="button" aria-label="Cerrar aviso" className="shrink-0 text-muted hover:text-fg" onClick={() => dismissToast(t.id)}>
              <X className="size-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
