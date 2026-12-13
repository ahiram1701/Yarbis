import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { RemoteStatus, Settings } from "../api/types";

/**
 * Acceso desde el movil.
 * - Tailscale (recomendado): HTTPS con certificado valido, solo dentro de tu tailnet,
 *   instalable como app y sin reiniciar Yarbis.
 * - IP: escucha en una IP propia (LAN/Tailscale) por HTTP; necesita reiniciar.
 */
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
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    api.remoteStatus().then(setStatus).catch(() => {});
  }, [api]);
  useEffect(refresh, [refresh]);
  useEffect(
    () =>
      api.onEngineEvent((event) => {
        if (event.type === "settings.updated") refresh();
      }),
    [api, refresh],
  );

  useEffect(() => {
    if (!status?.pairing_url) return setQr(null);
    QRCode.toDataURL(status.pairing_url, { margin: 1, width: 220 })
      .then(setQr)
      .catch(() => setQr(null));
  }, [status?.pairing_url]);

  const saved = status && status.enabled === remote.enabled && status.mode === remote.mode;
  const tailscale = remote.mode === "tailscale";

  const retry = async () => {
    setBusy(true);
    try {
      setStatus(await api.remoteRetry());
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-3">
      <h2 className="section-title">Móvil</h2>
      <p className="text-xs text-muted">
        Usa Yarbis desde el teléfono. Con Tailscale va cifrado (HTTPS), funciona fuera de casa, solo lo ven tus dispositivos y
        puedes instalarlo como app. Cada teléfono se empareja con un QR y puedes revocarlo cuando quieras.
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label="Activar acceso móvil"
          checked={remote.enabled}
          onChange={(e) => update({ remote: { ...remote, enabled: e.target.checked } })}
        />
        Activar acceso móvil
      </label>
      <div className="flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Tipo de conexión móvil">
        <label className="flex items-center gap-2">
          <input type="radio" name="remote-mode" checked={tailscale} onChange={() => update({ remote: { ...remote, mode: "tailscale" } })} />
          Tailscale con HTTPS (recomendado)
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" name="remote-mode" checked={!tailscale} onChange={() => update({ remote: { ...remote, mode: "ip" } })} />
          IP de la red (HTTP)
        </label>
      </div>

      {tailscale ? (
        <label className="field">
          <span>Puerto HTTPS en Tailscale</span>
          <input
            type="number"
            className="input w-32"
            aria-label="Puerto HTTPS"
            value={remote.https_port}
            onChange={(e) => update({ remote: { ...remote, https_port: Number(e.target.value) } })}
          />
        </label>
      ) : (
        <div className="flex gap-2">
          <select className="input" aria-label="IP de escucha" value={remote.host} onChange={(e) => update({ remote: { ...remote, host: e.target.value } })}>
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
            aria-label="Puerto móvil"
            value={remote.port}
            onChange={(e) => update({ remote: { ...remote, port: Number(e.target.value) } })}
          />
        </div>
      )}

      {remote.enabled && !saved && <p className="text-sm text-muted">Guarda los ajustes para aplicar el cambio.</p>}
      {status && remote.enabled && saved && (
        <div className="space-y-2 text-sm" data-testid="remote-status">
          {status.error ? (
            <div className="space-y-2 rounded-md border border-warn/40 bg-warn/10 p-3">
              <p className="text-warn">{status.error}</p>
              <button type="button" className="btn" disabled={busy} onClick={() => void retry()}>
                {busy ? "Probando…" : "Reintentar"}
              </button>
            </div>
          ) : (
            <p className="text-muted">
              {status.active
                ? `Disponible en ${status.url ?? `${status.host}:${status.port}`}`
                : tailscale
                  ? "Preparando el acceso por Tailscale…"
                  : "Reinicia Yarbis para empezar a escuchar en esa IP."}
              {status.ui_available ? "" : " (Esta instalación no incluye la interfaz web.)"}
            </p>
          )}
          {!status.error &&
            (status.pairing_url ? (
              <div className="flex items-start gap-4">
                {qr && <img src={qr} alt="QR de emparejado" className="rounded bg-white p-1" />}
                <div className="space-y-2">
                  <p>Escanéalo con el teléfono (con Tailscale activo en el).</p>
                  {tailscale && (
                    <p className="text-xs text-muted">Para instalarla: menú del navegador → «Instalar app» o «Añadir a pantalla de inicio».</p>
                  )}
                  <PairingCode api={api} />
                  <button type="button" className="btn" onClick={() => void api.remoteNewToken().then(setStatus)}>
                    Renovar (desconecta los móviles)
                  </button>
                  <button type="button" className="block text-danger hover:underline" onClick={() => void api.remoteRevoke().then(refresh)}>
                    Revocar acceso
                  </button>
                </div>
              </div>
            ) : (
              <button type="button" className="btn" onClick={() => void api.remoteNewToken().then(setStatus)}>
                Emparejar un móvil
              </button>
            ))}
        </div>
      )}
    </section>
  );
}

/** Codigo de 6 digitos para emparejar dentro de la app instalada (imprescindible en iPhone). */
function PairingCode({ api }: { api: ApiClient }) {
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!code) return;
    const tick = () => {
      const seconds = Math.max(0, Math.round((code.until - Date.now()) / 1000));
      setLeft(seconds);
      if (!seconds) setCode(null);
    };
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [code]);
  const create = () =>
    api
      .remotePairingCode()
      .then((c) => {
        setCode({ code: c.code, until: Date.now() + c.expires_in * 1000 });
        setError(null);
      })
      .catch((e: unknown) => setError(String(e)));
  if (!code)
    return (
      <div>
        <button type="button" className="btn" onClick={() => void create()}>
          Código para el celular
        </button>
        <p className="mt-1 text-xs text-muted">Para la app instalada en la pantalla de inicio (en iPhone es necesario).</p>
        {error && <p className="text-xs text-danger">{error}</p>}
      </div>
    );
  return (
    <div className="rounded-lg border border-border p-3" data-testid="pairing-code">
      <p className="font-mono text-3xl tracking-[0.3em]">
        {code.code.slice(0, 3)} {code.code.slice(3)}
      </p>
      <p className="text-xs text-muted">
        Escríbelo en la app del celular. Caduca en {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} y sirve una vez.
      </p>
    </div>
  );
}
