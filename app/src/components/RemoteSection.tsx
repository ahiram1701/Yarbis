import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { RemoteStatus, Settings } from "../api/types";

/** Acceso desde el movil: IP en la que escuchar (LAN o Tailscale) y QR de emparejado. */
export function RemoteSection({
  api,
  settings,
  update,
}: {
  api: ApiClient;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
}) {
  const remote = settings.remote;
  const [status, setStatus] = useState<RemoteStatus | null>(null);
  const [qr, setQr] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api.remoteStatus().then(setStatus).catch(() => {});
  }, [api]);
  useEffect(refresh, [refresh]);

  useEffect(() => {
    if (!status?.pairing_url) return setQr(null);
    QRCode.toDataURL(status.pairing_url, { margin: 1, width: 220 })
      .then(setQr)
      .catch(() => setQr(null));
  }, [status?.pairing_url]);

  return (
    <section className="space-y-3">
      <h2 className="section-title">Movil</h2>
      <p className="text-xs text-muted">
        Usa Yarbis desde el telefono en tu red o, mejor, con Tailscale (funciona fuera de casa y va cifrado). El motor solo escucha en la IP
        que elijas y pide un token de dispositivo que puedes revocar.
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label="Activar acceso movil"
          checked={remote.enabled}
          onChange={(e) => update({ remote: { ...remote, enabled: e.target.checked } })}
        />
        Activar acceso movil
      </label>
      <div className="flex gap-2">
        <select
          className="input"
          aria-label="IP de escucha"
          value={remote.host}
          onChange={(e) => update({ remote: { ...remote, host: e.target.value } })}
        >
          <option value="">Elige una IP…</option>
          {[...new Set([...(status?.addresses ?? []), ...(remote.host ? [remote.host] : [])])].map((ip) => (
            <option key={ip} value={ip}>
              {ip}
              {ip.startsWith("100.") ? " (Tailscale)" : ""}
            </option>
          ))}
        </select>
        <input
          type="number"
          className="input w-28"
          aria-label="Puerto movil"
          value={remote.port}
          onChange={(e) => update({ remote: { ...remote, port: Number(e.target.value) } })}
        />
      </div>
      {status && remote.enabled && (
        <div className="space-y-2 text-sm" data-testid="remote-status">
          <p className="text-muted">
            {status.active ? `Escuchando en ${status.host}:${status.port}.` : "Guarda y reinicia Yarbis para empezar a escuchar."}
            {status.ui_available ? "" : " (Esta instalacion no incluye la interfaz web.)"}
          </p>
          {status.pairing_url ? (
            <div className="flex items-start gap-4">
              {qr && <img src={qr} alt="QR de emparejado" className="rounded bg-white p-1" />}
              <div className="space-y-2">
                <p>Escanealo con el telefono.</p>
                <button type="button" className="btn" onClick={() => void api.remoteNewToken().then(setStatus)}>
                  Renovar (desconecta los moviles)
                </button>
                <button type="button" className="block text-danger hover:underline" onClick={() => void api.remoteRevoke().then(refresh)}>
                  Revocar acceso
                </button>
              </div>
            </div>
          ) : (
            <button type="button" className="btn" onClick={() => void api.remoteNewToken().then(setStatus)}>
              Emparejar un movil
            </button>
          )}
        </div>
      )}
    </section>
  );
}
