import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ForgedVersion } from "../api/types";

const STATUS: Record<string, string> = {
  draft: "borrador",
  quarantined: "en cuarentena",
  approved: "aprobada",
  revoked: "revocada",
};

function capabilityList(v: ForgedVersion): string[] {
  const c = v.capabilities;
  return [
    ...(c.network ?? []).map((h) => `red: ${h}`),
    ...(c.fs_read ?? []).map((p) => `leer: ${p}`),
    ...(c.fs_write ?? []).map((p) => `escribir: ${p}`),
    ...(c.subprocess ? ["lanzar procesos"] : []),
  ];
}

/** Herramientas forjadas por Yarbis: revisar codigo, tests y capacidades antes de aprobar. */
export function ForgeSection({ api }: { api: ApiClient }) {
  const [items, setItems] = useState<ForgedVersion[]>([]);
  const [backend, setBackend] = useState<{ backend: string; os_isolation: boolean } | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(() => api.listForged().then(setItems).catch(() => setItems([])), [api]);
  useEffect(() => {
    void load();
    api.forgeSandbox().then(setBackend).catch(() => setBackend(null));
  }, [api, load]);

  const act = async (v: ForgedVersion, action: "approve" | "revoke") => {
    if (action === "approve" && !window.confirm(`¿Aprobar ${v.name} v${v.version}? Podrá ejecutarse con las capacidades indicadas.`)) return;
    await api.setForgedStatus(v.name, v.version, action);
    await load();
  };

  return (
    <section className="space-y-3">
      <h2 className="section-title">Herramientas forjadas</h2>
      {backend && (
        <p className="text-xs text-muted">
          Aislamiento: {backend.backend}
          {backend.os_isolation ? "" : " (limites de proceso + guardia interna)"}
        </p>
      )}
      <ul className="space-y-2" aria-label="Herramientas forjadas">
        {items.map((v) => {
          const key = `${v.name}@${v.version}`;
          const caps = capabilityList(v);
          return (
            <li key={key} className="rounded-lg border border-border text-sm" data-testid="forged-tool">
              <button type="button" className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-hover" onClick={() => setOpen(open === key ? null : key)}>
                {v.status === "approved" ? <ShieldCheck className="size-4 text-ok" /> : <ShieldAlert className="size-4 text-warn" />}
                <span className="font-medium">{v.name}</span>
                <span className="text-muted">v{v.version}</span>
                <span className="ml-auto text-xs text-muted">{STATUS[v.status] ?? v.status}</span>
              </button>
              {open === key && (
                <div className="space-y-2 border-t border-border px-3 py-2">
                  <p>{v.description}</p>
                  <p className="text-xs">Capacidades: {caps.length ? caps.join(" · ") : "ninguna (solo calculo)"}</p>
                  {v.checks.length > 0 && <pre className="whitespace-pre-wrap text-xs text-danger">{v.checks.join("\n")}</pre>}
                  <p className="text-xs text-muted">Tests: {v.tests.map((t) => `${t.ok ? "✓" : "✗"} ${String(t.name)}`).join("  ")}</p>
                  <details>
                    <summary className="cursor-pointer text-xs">Código</summary>
                    <pre className="max-h-64 overflow-auto rounded bg-panel p-2 font-mono text-xs">{v.code}</pre>
                    <pre className="max-h-64 overflow-auto rounded bg-panel p-2 font-mono text-xs">{v.test_code}</pre>
                  </details>
                  <div className="flex gap-2">
                    {v.status === "quarantined" && (
                      <button type="button" className="btn" onClick={() => void act(v, "approve")}>
                        Aprobar
                      </button>
                    )}
                    {(v.status === "quarantined" || v.status === "approved") && (
                      <button type="button" className="btn" onClick={() => void act(v, "revoke")}>
                        Revocar
                      </button>
                    )}
                  </div>
                </div>
              )}
            </li>
          );
        })}
        {items.length === 0 && <li className="text-sm text-muted">Yarbis aún no ha creado herramientas.</li>}
      </ul>
    </section>
  );
}
