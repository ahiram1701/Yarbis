import { Clock, FileText, X, Zap } from "lucide-react";
import type { QueuedMessageView } from "../lib/chat-state";

/** Lo que has escrito mientras Yarbis trabaja y aun no ha leido. */
export function QueuedMessages({
  items,
  waitingPermission,
  onRemove,
  onSendNow,
}: {
  items: QueuedMessageView[];
  /** Espera tu «sí» o «no»: hasta entonces no lee nada mas. */
  waitingPermission: boolean;
  onRemove: (id: string) => void;
  onSendNow: () => void;
}) {
  if (!items.length) return null;
  return (
    <section className="chat-column mb-2 rounded-xl border border-border bg-panel px-3 py-2 text-sm" aria-label="Mensajes en espera" data-testid="queued-messages">
      <div className="flex items-center gap-2 text-xs text-muted" role="status">
        <Clock className="size-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1">
          {waitingPermission ? "Lo leerá cuando respondas al permiso." : "Lo leerá en cuanto acabe este paso."}
        </span>
        <button type="button" className="btn flex shrink-0 items-center gap-1 px-2 py-1 text-xs" title="Detener lo que hace y atender esto ya" onClick={onSendNow}>
          <Zap className="size-3.5" aria-hidden /> Enviar ya
        </button>
      </div>
      <ul className="mt-1 max-h-32 space-y-1 overflow-y-auto">
        {items.map((q) => (
          <li key={q.id} className="flex items-start gap-2">
            {q.attachments.length > 0 && (
              <span className="mt-0.5 flex shrink-0 items-center gap-1 text-xs text-muted" title={q.attachments.map((a) => a.name).join(", ")}>
                <FileText className="size-3.5" aria-hidden /> {q.attachments.length}
              </span>
            )}
            <span className="line-clamp-2 min-w-0 flex-1 whitespace-pre-wrap break-words">{q.text}</span>
            <button type="button" aria-label={`Quitar mensaje: ${q.text.slice(0, 40)}`} title="Quitar" className="btn-icon size-7 shrink-0 text-muted pointer-coarse:size-10" onClick={() => onRemove(q.id)}>
              <X className="size-4" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
