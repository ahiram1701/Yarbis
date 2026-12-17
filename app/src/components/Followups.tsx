import { AlarmClock, Pencil, Play, Sparkles, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { FollowupInfo, FollowupKind } from "../api/types";
import { FOLLOWUP_KINDS, KIND_SHORT, presets, repeatLabel, toLocalInput, whenLabel } from "../lib/followups";
import { toast } from "../lib/toast";

/** Seguimientos activos de una conversacion, al dia con los cambios del motor. */
export function useFollowups(api: ApiClient, conversationId: string | null) {
  const [items, setItems] = useState<FollowupInfo[]>([]);
  const load = useCallback(() => {
    if (!conversationId) return setItems([]);
    void api
      .listFollowups(conversationId)
      .then(setItems)
      .catch(() => {});
  }, [api, conversationId]);
  useEffect(() => {
    load();
    return api.onEngineEvent((event) => {
      if (event.type === "resync" || (event.type === "followup.changed" && event.conversation_id === conversationId)) load();
    });
  }, [api, conversationId, load]);
  return { items, reload: load };
}

/** Fichas de los seguimientos bajo la cabecera del chat. */
export function FollowupBar({
  api,
  items,
  onEdit,
  onChanged,
}: {
  api: ApiClient;
  items: FollowupInfo[];
  onEdit: (item: FollowupInfo) => void;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  const act = (promise: Promise<unknown>, done: string) =>
    void promise.then(() => (toast(done), onChanged())).catch(toast.error);
  // Solo el proximo; el resto, al desplegar (no se come el chat con varios).
  const shown = open ? items : items.slice(0, 1);
  return (
    <div className={`flex items-center gap-2 border-b border-border px-4 py-2 md:px-5 ${open ? "flex-wrap" : ""}`} data-testid="followup-bar">
      {shown.map((f) => (
        <div key={f.id} className="followup-chip group flex min-w-0 max-w-full shrink items-center gap-1.5 rounded-full border border-accent/40 bg-accent/10 py-1 pl-2.5 pr-1 text-xs" data-testid="followup-chip">
          <AlarmClock className="size-3.5 shrink-0 text-accent" aria-hidden />
          <button type="button" className="min-w-0 truncate text-left" title={`${f.instruction}${repeatLabel(f) ? ` (${repeatLabel(f)})` : ""}`} onClick={() => onEdit(f)}>
            <span className="font-medium">{whenLabel(f.due_at)}</span>
            <span className="text-muted"> · {KIND_SHORT[f.kind]}: {f.instruction}</span>
          </button>
          {f.created_by === "yarbis" && <Sparkles className="size-3 shrink-0 text-muted" aria-label="Lo creó Yarbis" />}
          <button type="button" className="btn-icon size-6 shrink-0" aria-label="Ejecutar ahora" title="Ejecutar ahora" onClick={() => act(api.runFollowup(f.id), "Seguimiento en marcha.")}>
            <Play className="size-3" />
          </button>
          <button type="button" className="btn-icon size-6 shrink-0" aria-label="Editar seguimiento" title="Editar" onClick={() => onEdit(f)}>
            <Pencil className="size-3" />
          </button>
          <button type="button" className="btn-icon size-6 shrink-0" aria-label="Cancelar seguimiento" title="Cancelar" onClick={() => act(api.cancelFollowup(f.id), "Seguimiento cancelado.")}>
            <X className="size-3" />
          </button>
        </div>
      ))}
      {items.length > 1 && (
        <button type="button" className="btn shrink-0 px-2 py-0.5 text-xs" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Menos" : `+${items.length - 1} más`}
        </button>
      )}
    </div>
  );
}

const REPEATS: { label: string; minutes: number | null }[] = [
  { label: "No", minutes: null },
  { label: "Cada hora", minutes: 60 },
  { label: "Cada 6 h", minutes: 360 },
  { label: "Cada día", minutes: 1440 },
  { label: "Cada semana", minutes: 10080 },
];

/** Crear o editar un seguimiento. */
export function FollowupDialog({
  api,
  conversationId,
  editing,
  onClose,
  onSaved,
}: {
  api: ApiClient;
  conversationId: string;
  editing: FollowupInfo | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const quick = presets();
  const [when, setWhen] = useState(toLocalInput(editing ? new Date(editing.due_at) : quick[quick.length > 3 ? 2 : 1]!.at));
  const [kind, setKind] = useState<FollowupKind>(editing?.kind ?? "remind");
  const [instruction, setInstruction] = useState(editing?.instruction ?? "");
  const [repeat, setRepeat] = useState<number | null>(editing?.repeat_minutes ?? null);
  const [untilDone, setUntilDone] = useState(editing?.until_done ?? false);
  const [saving, setSaving] = useState(false);

  const save = () => {
    const due = new Date(when);
    if (Number.isNaN(due.getTime())) return toast.error("Elige una fecha y hora.");
    setSaving(true);
    const text = instruction.trim() || "Da seguimiento a lo que hablamos.";
    const request = editing
      ? api.patchFollowup(editing.id, { instruction: text, kind, due_at: due.toISOString(), repeat_minutes: repeat ?? 0, until_done: untilDone })
      : api.createFollowup(conversationId, { instruction: text, kind, due_at: due.toISOString(), repeat_minutes: repeat, until_done: untilDone });
    void request
      .then(() => {
        toast(editing ? "Seguimiento actualizado." : `Seguimiento para ${whenLabel(due)}.`);
        onSaved();
        onClose();
      })
      .catch(toast.error)
      .finally(() => setSaving(false));
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" role="dialog" aria-modal aria-label="Dar seguimiento" onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div className="max-h-[calc(100dvh-2rem)] w-full max-w-md space-y-4 overflow-y-auto rounded-2xl border border-border bg-panel p-4 shadow-2xl" data-testid="followup-dialog">
        <div className="flex items-center gap-2">
          <AlarmClock className="size-5 text-accent" />
          <h2 className="flex-1 font-medium">{editing ? "Editar seguimiento" : "Dar seguimiento"}</h2>
          <button type="button" className="btn-icon" aria-label="Cerrar" onClick={onClose}>
            <X className="size-4" />
          </button>
        </div>
        <p className="text-xs text-muted">Yarbis volverá a esta conversación cuando toque, con todo su contexto, y te avisará.</p>

        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">¿Cuándo?</legend>
          <div className="flex flex-wrap gap-1.5">
            {quick.map((p) => (
              <button key={p.label} type="button" className={`btn px-2 py-1 text-xs ${toLocalInput(p.at) === when ? "border-accent text-accent" : ""}`} onClick={() => setWhen(toLocalInput(p.at))}>
                {p.label}
              </button>
            ))}
          </div>
          <input type="datetime-local" className="input w-full" aria-label="Fecha y hora" value={when} onChange={(e) => setWhen(e.target.value)} />
        </fieldset>

        <fieldset className="space-y-1.5">
          <legend className="mb-1 text-sm font-medium">¿Qué hago?</legend>
          {FOLLOWUP_KINDS.map((k) => (
            <label key={k.value} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2 ${kind === k.value ? "border-accent bg-accent/5" : "border-border"}`}>
              <input type="radio" name="followup-kind" className="mt-1 accent-[var(--color-accent)]" checked={kind === k.value} onChange={() => setKind(k.value)} />
              <span>
                <span className="block text-sm">{k.label}</span>
                <span className="block text-xs text-muted">{k.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <label className="field">
          <span>Instrucción (opcional)</span>
          <textarea
            className="input min-h-16 w-full resize-y"
            placeholder="Da seguimiento a lo que hablamos."
            maxLength={1000}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
          />
        </label>

        <div className="flex flex-wrap items-end gap-3">
          <label className="field">
            <span>Repetir</span>
            <select className="input" value={repeat ?? ""} onChange={(e) => setRepeat(e.target.value ? Number(e.target.value) : null)}>
              {REPEATS.map((r) => (
                <option key={r.label} value={r.minutes ?? ""}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input type="checkbox" className="accent-[var(--color-accent)]" checked={untilDone} onChange={(e) => setUntilDone(e.target.checked)} />
            Hasta lograrlo
          </label>
        </div>

        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button type="button" className="btn-primary" disabled={saving} onClick={save}>
            {editing ? "Guardar" : "Programar"}
          </button>
        </div>
      </div>
    </div>
  );
}

/** Marca en el chat donde Yarbis retomo la conversacion por un seguimiento. */
export function FollowupMarker({ label, instruction }: { label: string; instruction: string }) {
  return (
    <div className="msg-in flex items-center gap-2 py-1 text-xs text-muted" data-testid="followup-marker">
      <span className="h-px flex-1 bg-border" aria-hidden />
      <span className="flex min-w-0 max-w-[80%] items-center gap-1.5 rounded-full border border-border bg-panel px-2.5 py-1">
        <AlarmClock className="size-3.5 shrink-0 text-accent" aria-hidden />
        <span className="truncate">
          <span className="font-medium text-fg">Seguimiento</span> · {label}: {instruction}
        </span>
      </span>
      <span className="h-px flex-1 bg-border" aria-hidden />
    </div>
  );
}
