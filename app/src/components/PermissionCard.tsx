import { ShieldAlert } from "lucide-react";
import type { PermissionRequested } from "../api/types";

const RISK_STYLE: Record<string, string> = {
  read: "bg-ok/15 text-ok",
  write: "bg-warn/15 text-warn",
  execute: "bg-warn/15 text-warn",
  external: "bg-danger/15 text-danger",
  critical: "bg-danger/25 text-danger",
};

export function PermissionCard({
  request,
  onDecide,
}: {
  request: PermissionRequested;
  onDecide: (allowed: boolean, remember: boolean) => void;
}) {
  return (
    <div className="my-3 rounded-lg border border-warn/50 bg-warn/5 p-3" role="alertdialog" data-testid="permission-card">
      <div className="flex items-center gap-2">
        <ShieldAlert className="size-5 text-warn" />
        <span className="font-medium">Yarbis quiere usar</span>
        <span className="font-mono">{request.tool}</span>
        <span className={`rounded px-1.5 py-0.5 text-xs ${RISK_STYLE[request.risk] ?? ""}`}>{request.risk}</span>
      </div>
      <p className="mt-1 text-sm text-muted">{request.reason}</p>
      <pre className="mt-2 max-h-48 overflow-auto rounded bg-code p-2 text-xs">{JSON.stringify(request.input, null, 2)}</pre>
      <div className="mt-3 flex gap-2">
        <button type="button" className="btn-primary" onClick={() => onDecide(true, false)}>
          Permitir
        </button>
        <button type="button" className="btn" onClick={() => onDecide(true, true)}>
          Permitir siempre
        </button>
        <button type="button" className="btn-danger ml-auto" onClick={() => onDecide(false, false)}>
          Denegar
        </button>
      </div>
    </div>
  );
}
