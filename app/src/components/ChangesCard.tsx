import { FileDiff, Undo2 } from "lucide-react";
import { useState } from "react";
import type { FileChange } from "../api/types";

const STATUS: Record<FileChange["status"], string> = { created: "nuevo", modified: "modificado", deleted: "borrado" };

function DiffView({ diff }: { diff: string }) {
  return (
    <pre className="max-h-96 overflow-auto rounded bg-code p-2 text-xs" data-testid="diff">
      {diff.split("\n").map((line, i) => (
        <div
          key={i}
          className={
            line.startsWith("+") && !line.startsWith("+++")
              ? "text-ok"
              : line.startsWith("-") && !line.startsWith("---")
                ? "text-danger"
                : line.startsWith("@@")
                  ? "text-muted"
                  : ""
          }
        >
          {line || " "}
        </div>
      ))}
    </pre>
  );
}

export function ChangesCard({ files, onRevert }: { files: FileChange[]; onRevert: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  return (
    <div className="rounded-lg border border-border bg-panel p-3 text-sm" data-testid="changes-card">
      <div className="flex items-center gap-2">
        <FileDiff className="size-4 text-muted" />
        <span className="font-medium">
          {files.length} archivo{files.length === 1 ? "" : "s"} cambiado{files.length === 1 ? "" : "s"}
        </span>
        {confirming ? (
          <span className="ml-auto flex gap-2">
            <button type="button" className="btn-danger" onClick={onRevert}>
              Sí, revertir
            </button>
            <button type="button" className="btn" onClick={() => setConfirming(false)}>
              No
            </button>
          </span>
        ) : (
          <button type="button" className="btn ml-auto flex items-center gap-1" onClick={() => setConfirming(true)}>
            <Undo2 className="size-4" /> Revertir
          </button>
        )}
      </div>
      <ul className="mt-2 space-y-1">
        {files.map((f) => (
          <li key={f.path}>
            <button
              type="button"
              className="flex w-full items-center gap-2 rounded px-1 text-left hover:bg-hover"
              onClick={() => setOpen(open === f.path ? null : f.path)}
            >
              <span className="font-mono">{f.path}</span>
              <span className="text-xs text-muted">{STATUS[f.status]}</span>
            </button>
            {open === f.path && <DiffView diff={f.diff} />}
          </li>
        ))}
      </ul>
    </div>
  );
}
