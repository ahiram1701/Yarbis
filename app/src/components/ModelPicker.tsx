import { Check, ChevronDown, RefreshCw, Search, Wrench } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ProviderModels } from "../api/types";
import { badges, filterGroups, flatChoices, sameChoice, type ModelChoice } from "../lib/models";

// Una sola peticion compartida entre selectores abiertos a la vez (chat y Ajustes).
let shared: { api: ApiClient; promise: Promise<ProviderModels[]> } | null = null;
function loadModels(api: ApiClient, refresh: boolean): Promise<ProviderModels[]> {
  if (!refresh && shared?.api === api) return shared.promise;
  const promise = api.listAllModels(refresh);
  shared = { api, promise };
  promise.catch(() => {
    if (shared?.promise === promise) shared = null;
  });
  return promise;
}

/**
 * Selector de modelo con busqueda, agrupado por proveedor.
 * - `value` null + `defaultLabel`: la conversacion usa el modelo por defecto.
 * - Se puede escribir un modelo que no este en la lista (p. ej. uno por descargar).
 */
export function ModelPicker({
  api,
  value,
  onChange,
  defaultLabel,
  onReset,
  compact = false,
  label = "Modelo",
}: {
  api: ApiClient;
  value: ModelChoice | null;
  onChange: (choice: ModelChoice) => void;
  defaultLabel?: string;
  onReset?: () => void;
  compact?: boolean;
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const [groups, setGroups] = useState<ProviderModels[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();

  const load = useCallback(
    (refresh = false) => {
      setLoading(true);
      setFailure(null);
      loadModels(api, refresh)
        .then(setGroups)
        .catch((e: unknown) => setFailure(String(e)))
        .finally(() => setLoading(false));
    },
    [api],
  );

  // Al guardar ajustes (proveedor nuevo, URL o clave) la lista puede cambiar.
  useEffect(
    () =>
      api.onEngineEvent((event) => {
        if (event.type !== "settings.updated") return;
        shared = null;
        setGroups(null);
      }),
    [api],
  );

  useEffect(() => {
    if (open && !groups) load();
  }, [open, groups, load]);

  // Solo al abrir: si la lista llega mientras se escribe, no se borra lo escrito.
  useEffect(() => {
    if (!open) return;
    setQuery("");
    setTimeout(() => input.current?.focus(), 0);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const visible = useMemo(() => filterGroups(groups ?? [], query), [groups, query]);
  const choices = useMemo(() => flatChoices(visible), [visible]);
  const typed = query.trim();
  const manualProvider = value?.provider ?? groups?.[0]?.provider;
  const offerManual = typed !== "" && manualProvider !== undefined && !choices.some((c) => c.model === typed);
  const total = choices.length + (offerManual ? 1 : 0);

  useEffect(() => setActive(0), [query]);

  const pick = (choice: ModelChoice) => {
    onChange(choice);
    setOpen(false);
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, Math.max(total - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const choice = choices[active];
      if (choice) pick(choice);
      else if (offerManual && manualProvider) pick({ provider: manualProvider, model: typed });
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  const providerLabel = (id: string) => groups?.find((g) => g.provider === id)?.label ?? id;
  const current = value ? value.model : (defaultLabel ?? "Elige un modelo");

  let index = -1;
  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={compact ? "btn flex max-w-[9.5rem] items-center gap-1 py-1 md:max-w-full" : "input flex items-center gap-2 text-left"}
        onClick={() => setOpen(!open)}
      >
        <span className="truncate">{current}</span>
        {!compact && value && <span className="ml-auto shrink-0 text-xs text-muted">{providerLabel(value.provider)}</span>}
        <ChevronDown className="size-4 shrink-0 text-muted" />
      </button>
      {open && (
        <div
          className={`absolute z-40 mt-1 w-[26rem] max-w-[92vw] rounded-lg border border-border bg-panel shadow-lg ${compact ? "left-0 md:left-auto md:right-0" : "left-0"}`}
          role="dialog"
          aria-label="Elegir modelo"
        >
          <div className="flex items-center gap-2 border-b border-border px-3 py-2">
            <Search className="size-4 text-muted" />
            <input
              ref={input}
              role="combobox"
              aria-label="Buscar modelo"
              aria-controls={listId}
              aria-expanded
              aria-activedescendant={total ? `${listId}-${active}` : undefined}
              className="min-w-0 flex-1 bg-transparent text-sm outline-none"
              placeholder="Buscar o escribir un modelo…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={onKey}
            />
            <button type="button" className="btn-icon size-7" aria-label="Recargar modelos" title="Recargar" onClick={() => load(true)}>
              <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
          <ul id={listId} role="listbox" aria-label="Modelos" className="max-h-80 overflow-y-auto py-1 text-sm">
            {onReset && defaultLabel && !typed && (
              <li>
                <button
                  type="button"
                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-hover"
                  onClick={() => {
                    onReset();
                    setOpen(false);
                  }}
                >
                  <span className="flex-1 truncate">{defaultLabel}</span>
                  {!value && <Check className="size-4 text-accent" />}
                </button>
              </li>
            )}
            {loading && !groups && <li className="px-3 py-2 text-muted">Cargando modelos…</li>}
            {failure && <li className="px-3 py-2 text-danger">{failure}</li>}
            {visible.map((group) => (
              <li key={group.provider} role="presentation">
                <div className="px-3 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-muted">{group.label}</div>
                {group.error && <div className="px-3 pb-1 text-xs text-warn">{group.error}</div>}
                <ul role="group" aria-label={group.label}>
                  {group.models.map((model) => {
                    index += 1;
                    const i = index;
                    const choice = { provider: group.provider, model: model.id };
                    const selected = sameChoice(choice, value);
                    return (
                      <li
                        key={model.id}
                        id={`${listId}-${i}`}
                        role="option"
                        aria-selected={selected}
                        className={`flex cursor-pointer items-center gap-2 px-3 py-1.5 ${i === active ? "bg-hover" : ""}`}
                        onMouseEnter={() => setActive(i)}
                        onClick={() => pick(choice)}
                      >
                        <span className="min-w-0 flex-1 truncate">{model.id}</span>
                        {model.tools === true && (
                          <span title="Admite herramientas" className="text-ok">
                            <Wrench className="size-3.5" aria-label="herramientas" />
                          </span>
                        )}
                        {model.tools === false && (
                          <span className="text-xs text-muted" title="Sin herramientas: Yarbis no podrá usar archivos, web, etc.">
                            sin herramientas
                          </span>
                        )}
                        {badges(model).map((b) => (
                          <span key={b} className="rounded bg-code px-1 text-[0.7rem] text-muted">
                            {b}
                          </span>
                        ))}
                        {selected && <Check className="size-4 text-accent" />}
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
            {offerManual && manualProvider && (
              <li
                id={`${listId}-${choices.length}`}
                role="option"
                aria-selected={false}
                className={`cursor-pointer px-3 py-1.5 ${active === choices.length ? "bg-hover" : ""}`}
                onMouseEnter={() => setActive(choices.length)}
                onClick={() => pick({ provider: manualProvider, model: typed })}
              >
                Usar «{typed}» con {providerLabel(manualProvider)}
              </li>
            )}
            {groups && !visible.length && !offerManual && <li className="px-3 py-2 text-muted">Sin resultados.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
