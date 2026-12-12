import { useState } from "react";
import type { ApiClient } from "../api/client";
import type { ImportReport } from "../api/types";

/** Trae perfil, recuerdos, historial y proveedores de Yarbis 0.x (state.json). */
export function LegacyImportSection({ api }: { api: ApiClient }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setReport(await api.importLegacy(path.trim()));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-3">
      <h2 className="section-title">Importar de Yarbis 0.x</h2>
      <p className="text-xs text-muted">Indica la carpeta donde tenias Yarbis 0.x (o su state.json). Las claves pasan al almacen seguro del sistema.</p>
      <div className="flex gap-2">
        <input
          className="input flex-1"
          aria-label="Carpeta de Yarbis 0.x"
          placeholder="C:\Users\tu\Yarbis"
          value={path}
          onChange={(e) => setPath(e.target.value)}
        />
        <button type="button" className="btn" disabled={busy || !path.trim()} onClick={() => void run()}>
          Importar
        </button>
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
      {report && (
        <p className="text-sm" data-testid="legacy-report">
          {report.skipped
            ? "Ya se habia importado."
            : `Importados ${report.memories} recuerdos y ${report.messages} mensajes.`}
          {report.warnings.map((w) => (
            <span key={w} className="block text-muted">
              {w}
            </span>
          ))}
        </p>
      )}
    </section>
  );
}
