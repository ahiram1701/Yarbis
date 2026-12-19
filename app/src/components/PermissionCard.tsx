import { Eye, Globe, Pencil, ShieldAlert, SquareTerminal, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { PermissionRequested } from "../api/types";
import { useAppearance } from "../hooks/useAppearance";

const RISKS: Record<string, { label: string; hint: string; icon: LucideIcon; tone: string; chip: string }> = {
  read: { label: "Lectura", hint: "Solo mira, no cambia nada.", icon: Eye, tone: "border-ok/50 bg-ok/5", chip: "bg-ok/15 text-ok" },
  write: { label: "Escritura", hint: "Crea o cambia archivos.", icon: Pencil, tone: "border-warn/50 bg-warn/5", chip: "bg-warn/15 text-warn" },
  execute: { label: "Ejecución", hint: "Ejecuta un programa o comando en tu equipo.", icon: SquareTerminal, tone: "border-warn/50 bg-warn/5", chip: "bg-warn/15 text-warn" },
  external: { label: "Externo", hint: "Envía o publica algo fuera de tu equipo.", icon: Globe, tone: "border-danger/50 bg-danger/5", chip: "bg-danger/15 text-danger" },
  critical: { label: "Crítico", hint: "Controla el equipo (ratón, teclado…). El permiso dura media hora.", icon: ShieldAlert, tone: "border-danger/60 bg-danger/10", chip: "bg-danger/25 text-danger" },
};

/** Lo esencial de la peticion en una linea: el comando, la ruta o la URL. */
export function summarizeInput(input: Record<string, unknown>): { label: string; value: string } | null {
  for (const [key, label] of [
    ["command", "Comando"],
    ["path", "Ruta"],
    ["url", "Dirección"],
    ["query", "Búsqueda"],
    ["name", "Nombre"],
  ] as const) {
    const value = input[key];
    if (typeof value === "string" && value.trim()) return { label, value };
  }
  const first = Object.entries(input).find(([, v]) => typeof v === "string" && v.trim());
  return first ? { label: first[0], value: first[1] as string } : null;
}

export function PermissionCard({
  request,
  onDecide,
}: {
  request: PermissionRequested;
  onDecide: (allowed: boolean, remember: boolean) => Promise<void> | void;
}) {
  const { assistant_name: name } = useAppearance();
  const [busy, setBusy] = useState(false);
  const card = useRef<HTMLDivElement>(null);
  const risk = RISKS[request.risk] ?? RISKS.execute!;
  const Icon = risk.icon;
  const summary = summarizeInput(request.input);
  const rule = request.remember_rule ?? null;
  const forTask = !!request.task_grant;

  // Que se vea al llegar (p. ej. al abrirla desde un aviso).
  // Con llaves: en Chromium reciente scrollIntoView devuelve una Promise y React la tomaria por la limpieza.
  useEffect(() => {
    void card.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, []);

  const decide = async (allowed: boolean, remember = false) => {
    if (busy) return;
    setBusy(true);
    try {
      await onDecide(allowed, remember);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      ref={card}
      tabIndex={-1}
      className={`my-3 rounded-xl border p-3 outline-none focus-visible:ring-2 focus-visible:ring-accent/50 ${risk.tone}`}
      role="alertdialog"
      aria-label={`Permiso para ${request.tool}`}
      aria-describedby={`perm-${request.request_id}`}
      data-testid="permission-card"
      onKeyDown={(e) => {
        // Esc deniega; Intro solo permite si el foco esta en la tarjeta (no en un boton).
        if (e.key === "Escape") {
          e.preventDefault();
          void decide(false);
        } else if (e.key === "Enter" && e.target === e.currentTarget) {
          e.preventDefault();
          void decide(true, forTask);
        }
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Icon className="size-5 shrink-0" aria-hidden />
        <span className="font-medium">{name} quiere usar</span>
        <code className="rounded bg-code px-1.5 py-0.5 text-sm">{request.tool}</code>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${risk.chip}`} title={risk.hint}>
          {risk.label}
        </span>
      </div>
      <p id={`perm-${request.request_id}`} className="mt-1 text-sm text-muted">
        {risk.hint}
        {/* «modo ask: riesgo critical» solo repite el modo y el riesgo (y en ingles): se ve
            el motivo cuando aporta algo, p. ej. la regla que lo pidio. */}
        {request.reason && !/^modo /.test(request.reason) && <span className="opacity-80"> ({request.reason})</span>}
      </p>
      {summary && (
        <div className="mt-2 rounded-lg bg-code px-3 py-2 text-sm">
          <span className="block text-xs text-muted">{summary.label}</span>
          <code className="block max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono">{summary.value}</code>
        </div>
      )}
      <details className="mt-2 text-xs text-muted">
        <summary className="cursor-pointer select-none hover:text-fg">Ver todos los detalles</summary>
        <pre className="mt-1 max-h-48 overflow-auto rounded-lg bg-code p-2">{JSON.stringify(request.input, null, 2)}</pre>
      </details>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {forTask ? (
          <>
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void decide(true, true)}>
              Permitir 30 min
            </button>
            <button type="button" className="btn" disabled={busy} onClick={() => void decide(true)}>
              Solo esta vez
            </button>
          </>
        ) : (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void decide(true)}>
            Permitir
          </button>
        )}
        {rule && (
          <button type="button" className="btn" disabled={busy} onClick={() => void decide(true, true)} title={`Guarda la regla ${rule}`}>
            Permitir siempre
          </button>
        )}
        <button type="button" className="btn-danger ml-auto" disabled={busy} onClick={() => void decide(false)}>
          Denegar
        </button>
      </div>
      {forTask && (
        <p className="mt-2 text-xs text-muted">
          «Permitir 30 min» deja que {name} use el ratón y el teclado en esta conversación sin volver a preguntar (la media hora se renueva mientras lo usa). Puedes detenerlo cuando quieras.
        </p>
      )}
      {rule && (
        <p className="mt-2 text-xs text-muted">
          «Permitir siempre» guarda <code className="rounded bg-code px-1">{rule}</code>; puedes quitarla en Ajustes → Permisos.
        </p>
      )}
    </div>
  );
}
