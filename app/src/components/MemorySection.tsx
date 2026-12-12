import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { MemoryEntry } from "../api/types";

/** Lo que Yarbis recuerda: buscar, anadir y olvidar. */
export function MemorySection({ api }: { api: ApiClient }) {
  const [query, setQuery] = useState("");
  const [entries, setEntries] = useState<MemoryEntry[]>([]);
  const [draft, setDraft] = useState("");

  const load = useCallback(
    (q: string) => api.listMemories(q).then(setEntries).catch(() => setEntries([])),
    [api],
  );

  useEffect(() => {
    const timer = setTimeout(() => void load(query), 200);
    return () => clearTimeout(timer);
  }, [load, query]);

  const add = async () => {
    if (!draft.trim()) return;
    await api.addMemory(draft.trim());
    setDraft("");
    await load(query);
  };

  return (
    <section className="space-y-3">
      <h2 className="section-title">Memoria</h2>
      <input className="input" aria-label="Buscar en la memoria" placeholder="Buscar…" value={query} onChange={(e) => setQuery(e.target.value)} />
      <ul className="max-h-72 space-y-1 overflow-y-auto" aria-label="Recuerdos">
        {entries.map((m) => (
          <li key={m.id} className="group flex items-start gap-2 rounded px-2 py-1 text-sm hover:bg-hover">
            <span className="flex-1">
              {m.content}
              {m.tags.length > 0 && <span className="ml-2 text-xs text-muted">{m.tags.join(", ")}</span>}
            </span>
            <button
              type="button"
              aria-label={`Olvidar recuerdo ${m.id}`}
              className="invisible text-muted hover:text-danger group-hover:visible"
              onClick={() => void api.deleteMemory(m.id).then(() => load(query))}
            >
              <Trash2 className="size-4" />
            </button>
          </li>
        ))}
        {entries.length === 0 && <li className="text-sm text-muted">Sin recuerdos.</li>}
      </ul>
      <div className="flex gap-2">
        <input
          className="input"
          aria-label="Nuevo recuerdo"
          placeholder="Algo que Yarbis deba recordar"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void add()}
        />
        <button type="button" className="btn" onClick={() => void add()}>
          Anadir
        </button>
      </div>
    </section>
  );
}
