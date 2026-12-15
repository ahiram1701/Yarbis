import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";

/** Latencia en ms -> calidad del enlace. */
export function linkQuality(ms: number | null): "sin enlace" | "óptimo" | "estable" | "lento" {
  if (ms === null) return "sin enlace";
  if (ms < 120) return "óptimo";
  if (ms < 450) return "estable";
  return "lento";
}

/** 12345 -> "12,3 k". */
export function shortCount(n: number): string {
  if (n < 1000) return String(n);
  return `${(n / 1000).toLocaleString("es", { maximumFractionDigits: 1 })} k`;
}

/**
 * Franja de estado del tema Holograma bajo la cabecera del chat: hora, modelo, enlace con
 * el motor (latencia medida con /api/health cada 20 s) y tokens de esta sesion de chat.
 * En el movil se queda con lo esencial.
 */
export function HudStatus({
  api,
  model,
  usage,
  busy,
}: {
  api: ApiClient;
  model: { provider: string; model: string } | null;
  usage: { input: number; output: number };
  busy: boolean;
}) {
  const [now, setNow] = useState(() => new Date());
  const [latency, setLatency] = useState<number | null>(null);

  useEffect(() => {
    const t = setInterval(() => !document.hidden && setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    let alive = true;
    const ping = async () => {
      if (document.hidden) return;
      const start = performance.now();
      try {
        await api.health();
        if (alive) setLatency(Math.round(performance.now() - start));
      } catch {
        if (alive) setLatency(null);
      }
    };
    void ping();
    const t = setInterval(() => void ping(), 20_000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [api]);

  const quality = linkQuality(latency);
  return (
    <div className="hud-status flex items-center gap-x-4 overflow-hidden whitespace-nowrap px-3 py-1 text-muted md:px-5" data-testid="hud-status" aria-label="Estado del sistema">
      <span>
        <b>{now.toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</b>
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className={`size-1.5 rounded-full ${latency === null ? "bg-danger" : quality === "lento" ? "bg-warn" : "bg-ok"} ${busy ? "animate-pulse" : ""}`} />
        Enlace <b>{latency === null ? "—" : `${latency} ms`}</b>
      </span>
      <span>
        Estado <b>{busy ? "procesando" : "en espera"}</b>
      </span>
      {model && (
        <span className="hidden min-w-0 truncate sm:inline">
          Núcleo <b>{model.model}</b>
        </span>
      )}
      {usage.input + usage.output > 0 && (
        <span className="ml-auto hidden md:inline">
          Tokens <b>{shortCount(usage.input)}</b> ↑ <b>{shortCount(usage.output)}</b> ↓
        </span>
      )}
    </div>
  );
}
