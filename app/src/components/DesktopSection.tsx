import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import { getDesktopPrefs, isDesktop, setDesktopPrefs, type DesktopPrefs } from "../lib/desktop";

/** Segundo plano: seguir funcionando con la ventana cerrada e iniciar con el sistema. */
export function DesktopSection({ api }: { api: ApiClient }) {
  const [prefs, setPrefs] = useState<DesktopPrefs | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [service, setService] = useState(false);
  const [shortcut, setShortcut] = useState("");

  useEffect(() => {
    if (!isDesktop()) return;
    getDesktopPrefs()
      .then((p) => {
        setPrefs(p);
        setShortcut(p.quickShortcut ?? "");
      })
      .catch((e: unknown) => setStatus(String(e)));
    api.serviceStatus().then((s) => setService(s.installed)).catch(() => {});
  }, [api]);

  const removeService = async () => {
    try {
      setService((await api.removeService()).installed);
    } catch (e) {
      setStatus(String(e));
    }
  };

  if (!isDesktop() || !prefs) return null;

  const change = async (patch: Partial<DesktopPrefs>) => {
    try {
      setPrefs(await setDesktopPrefs({ ...prefs, ...patch }));
      setStatus(null);
    } catch (e) {
      setStatus(String(e));
    }
  };

  return (
    <section className="space-y-3">
      <h2 className="section-title">Segundo plano</h2>
      <p className="text-xs text-muted">
        Con la ventana cerrada, Yarbis sigue en la bandeja del sistema (junto al reloj): el móvil, Telegram y las tareas programadas
        siguen funcionando. Para cerrarlo del todo: icono de la bandeja → «Salir de Yarbis».
      </p>
      {!prefs.trayAvailable && (
        <p className="text-sm text-warn">Este escritorio no tiene bandeja del sistema: cerrar la ventana cierra Yarbis.</p>
      )}
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label="Seguir funcionando al cerrar la ventana"
          checked={prefs.backgroundOnClose}
          disabled={!prefs.trayAvailable}
          onChange={(e) => void change({ backgroundOnClose: e.target.checked })}
        />
        Seguir funcionando al cerrar la ventana
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label="Iniciar Yarbis con el sistema"
          checked={prefs.startWithSystem}
          onChange={(e) => void change({ startWithSystem: e.target.checked })}
        />
        Iniciar Yarbis con el sistema (en la bandeja, sin abrir la ventana)
      </label>
      <label className="field">
        <span>Atajo para hablar con Yarbis desde cualquier sitio (abre una ventana pequeña encima de todo; vacío = ninguno)</span>
        <div className="flex gap-2">
          <input
            className="input w-48"
            aria-label="Atajo de la ventana rápida"
            placeholder="Alt+Space"
            value={shortcut}
            onChange={(e) => setShortcut(e.target.value)}
          />
          <button
            type="button"
            className="btn"
            disabled={shortcut.trim() === (prefs.quickShortcut ?? "")}
            onClick={() => void change({ quickShortcut: shortcut.trim() })}
          >
            Guardar atajo
          </button>
        </div>
      </label>
      {service && (
        <div className="space-y-2 rounded-md border border-border p-3 text-sm">
          <p>
            Tienes instalado el servicio de Yarbis de la terminal (<code>yarbis service install</code>). Con la bandeja ya no hace
            falta, y tenerlo a la vez arranca un segundo motor.
          </p>
          <button type="button" className="btn" onClick={() => void removeService()}>
            Quitar el servicio y usar la bandeja
          </button>
        </div>
      )}
      {status && <p className="text-sm text-danger">{status}</p>}
    </section>
  );
}

/**
 * Al activar el movil o Telegram, encender el inicio con el sistema: si no, tras
 * reiniciar el equipo nadie atenderia al telefono. Devuelve un aviso para mostrar.
 */
export async function ensureStartsWithSystem(): Promise<string | null> {
  if (!isDesktop()) return null;
  const prefs = await getDesktopPrefs();
  if (prefs.startWithSystem) return null;
  await setDesktopPrefs({ ...prefs, startWithSystem: true, backgroundOnClose: prefs.trayAvailable || prefs.backgroundOnClose });
  return "Yarbis se iniciará con el sistema para que el móvil y Telegram funcionen siempre (puedes cambiarlo en Segundo plano).";
}
