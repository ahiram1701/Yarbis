import { Loader2, RefreshCw } from "lucide-react";
import { useState } from "react";

export interface Choice {
  value: string;
  label?: string;
}

const OTHER = "__otro__";

/**
 * Elegir de una lista (modelos, voces...) sin tener que escribir. "Otro…" abre un
 * cuadro de texto para lo que no este en la lista; el valor actual siempre aparece.
 */
export function ChoiceInput({
  label,
  value,
  choices,
  onChange,
  empty,
  loading,
  error,
  onRefresh,
  placeholder,
}: {
  label: string;
  value: string;
  choices: Choice[];
  onChange: (value: string) => void;
  /** Texto de la opcion vacia (p. ej. "El primero instalado"); sin ella no se puede dejar vacio. */
  empty?: string;
  loading?: boolean;
  error?: string | null;
  onRefresh?: () => void;
  placeholder?: string;
}) {
  const known = choices.some((c) => c.value === value) || (empty !== undefined && value === "");
  const [typing, setTyping] = useState(!known && value !== "");
  const custom = typing || !known;
  const options = [...choices];
  if (custom && value && !choices.some((c) => c.value === value)) options.unshift({ value, label: `${value} (escrito)` });

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-1">
        <select
          className="input min-w-0 flex-1"
          aria-label={label}
          value={typing ? OTHER : value}
          onChange={(e) => {
            if (e.target.value === OTHER) {
              setTyping(true);
              return;
            }
            setTyping(false);
            onChange(e.target.value);
          }}
        >
          {empty !== undefined && <option value="">{empty}</option>}
          {options.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label ?? c.value}
            </option>
          ))}
          <option value={OTHER}>Otro…</option>
        </select>
        {onRefresh && (
          <button type="button" className="btn-icon shrink-0" aria-label={`Actualizar ${label.toLowerCase()}`} title="Volver a buscar" onClick={onRefresh} disabled={loading}>
            {loading ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
          </button>
        )}
      </div>
      {typing && (
        <input
          className="input"
          aria-label={`${label} (escrito)`}
          placeholder={placeholder ?? "Escribe el nombre exacto"}
          value={value}
          autoFocus
          onChange={(e) => onChange(e.target.value.trim())}
        />
      )}
      {error && <p className="text-xs text-warn">{error}</p>}
    </div>
  );
}
