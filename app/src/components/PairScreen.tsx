import { useState } from "react";
import { pairWithCode, type EngineConnection } from "../api/connection";
import { Avatar } from "./Avatar";

/**
 * Movil sin emparejar: se escribe el codigo de 6 digitos de Ajustes → Movil.
 * (En iPhone la app instalada no ve lo que el QR guardo en Safari.)
 */
export function PairScreen({ reason, onPaired }: { reason?: string; onPaired: (conn: EngineConnection) => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const digits = code.replace(/\D/g, "");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (digits.length !== 6) return setError("Escribe los 6 digitos");
    setBusy(true);
    setError(null);
    try {
      onPaired(await pairWithCode(digits));
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid h-full place-items-center p-6">
      <form onSubmit={(e) => void submit(e)} className="w-full max-w-sm space-y-5 text-center">
        <div className="flex justify-center">
          <Avatar size={64} />
        </div>
        <h1 className="text-xl font-semibold">Empareja este dispositivo</h1>
        {reason && <p className="text-sm text-danger">{reason}</p>}
        <p className="text-sm text-muted">
          En Yarbis de tu computadora ve a <b>Ajustes → Móvil</b> y pulsa <b>«Código para el celular»</b>. Escríbelo aquí:
        </p>
        <input
          aria-label="Código de emparejado"
          className="input text-center text-3xl tracking-[0.4em]"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={7}
          placeholder="000000"
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            setError(null);
          }}
          autoFocus
        />
        {error && <p className="text-sm text-danger">{error}</p>}
        <button type="submit" className="btn-primary w-full py-2" disabled={busy}>
          {busy ? "Emparejando…" : "Emparejar"}
        </button>
        <p className="text-xs text-muted">También puedes escanear el QR, pero en iPhone la app instalada necesita el código.</p>
      </form>
    </div>
  );
}
