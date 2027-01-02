import { Plus, X } from "lucide-react";
import { useState } from "react";
import { MODES, chatMode, type Mode, type Settings } from "../api/types";

type Kind = "allow" | "ask" | "deny";

const KINDS: { kind: Kind; title: string; hint: string; chip: string }[] = [
  { kind: "allow", title: "Permitir sin preguntar", hint: "Lo que aprobaste con «Permitir siempre» aparece aquí.", chip: "border-ok/40 bg-ok/10" },
  { kind: "ask", title: "Preguntar siempre", hint: "Aunque el modo lo permitiera, pide confirmación.", chip: "border-warn/40 bg-warn/10" },
  { kind: "deny", title: "Bloquear", hint: "Nunca se ejecuta (gana a las demás reglas).", chip: "border-danger/40 bg-danger/10" },
];

/** Misma sintaxis que el motor: herramienta o herramienta(sujeto con * y ?). */
const RULE = /^\s*[A-Za-z0-9_.*?\-[\]]+\s*(\(.*\))?\s*$/;
export const validRule = (text: string) => RULE.test(text) && !text.includes("\n");

function RuleList({
  kind,
  title,
  hint,
  chip,
  rules,
  onChange,
}: {
  kind: Kind;
  title: string;
  hint: string;
  chip: string;
  rules: string[];
  onChange: (rules: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  const text = draft.trim();
  const invalid = text !== "" && !validRule(text);
  const add = () => {
    if (!text || invalid) return;
    if (!rules.includes(text)) onChange([...rules, text]);
    setDraft("");
  };
  return (
    <div className="space-y-2 rounded-xl border border-border p-3" data-testid={`rules-${kind}`}>
      <div>
        <h3 className="text-sm font-medium">{title}</h3>
        <p className="text-xs text-muted">{hint}</p>
      </div>
      {rules.length === 0 ? (
        <p className="text-xs italic text-muted">Ninguna regla.</p>
      ) : (
        <ul className="flex flex-wrap gap-1.5" aria-label={title}>
          {rules.map((rule) => (
            <li key={rule} className={`flex max-w-full items-center gap-1 rounded-full border py-0.5 pl-2.5 pr-1 text-xs ${chip}`}>
              <code className="truncate" title={rule}>
                {rule}
              </code>
              <button
                type="button"
                aria-label={`Quitar ${rule}`}
                className="grid size-5 shrink-0 place-items-center rounded-full hover:bg-hover"
                onClick={() => onChange(rules.filter((r) => r !== rule))}
              >
                <X className="size-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          add();
        }}
      >
        <input
          className={`input py-1 font-mono text-xs ${invalid ? "border-danger" : ""}`}
          aria-label={`Nueva regla: ${title}`}
          aria-invalid={invalid}
          placeholder="p. ej. shell(git status*)"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit" className="btn flex shrink-0 items-center gap-1 py-1 text-xs" disabled={!text || invalid}>
          <Plus className="size-3.5" /> Añadir
        </button>
      </form>
      {invalid && <p className="text-xs text-danger">Formato: herramienta o herramienta(sujeto), p. ej. write_file(docs/*).</p>}
    </div>
  );
}

export function PermissionsSection({ settings, update }: { settings: Settings; update: (patch: Partial<Settings>) => void }) {
  const permissions = settings.permissions;
  const current = chatMode(permissions.mode as Mode);
  return (
    <section className="space-y-4">
      <h2 className="section-title">Permisos</h2>
      <div className="field">
        <span>Modo por defecto (cada conversación puede cambiarlo)</span>
        <div role="radiogroup" aria-label="Modo por defecto" className="grid gap-1.5 sm:grid-cols-2">
          {MODES.map((m) => (
            <button
              key={m.value}
              type="button"
              role="radio"
              aria-checked={current === m.value}
              className={`rounded-xl border px-3 py-2 text-left ${current === m.value ? "border-accent bg-accent/10 ring-1 ring-accent/40" : "border-border hover:bg-hover"}`}
              onClick={() => update({ permissions: { ...permissions, mode: m.value as Mode } })}
            >
              <span className="block text-sm font-medium">{m.label}</span>
              <span className="block text-xs text-muted">{m.hint}</span>
            </button>
          ))}
        </div>
      </div>
      {current === "full" && (
        <p role="alert" data-testid="full-mode-warning" className="rounded-xl border border-warn/40 bg-warn/10 px-3 py-2 text-xs">
          Yarbis podrá usar tu ratón, teclado, la terminal y la web sin preguntar. También en lo que hace solo (seguimientos y tareas
          programadas), aunque no estés delante. Las herramientas que forje, las automatizaciones que proponga y la IA
          de sus apps se activan solas. Las reglas «Bloquear» y «Preguntar siempre» siguen valiendo.
        </p>
      )}
      <p className="text-xs text-muted">
        Salvo en «Todo permitido», las acciones críticas (controlar el ratón y el teclado) piden permiso sea cual sea el modo o las reglas; si lo das, vale
        media hora en esa conversación. «Permitir siempre» en una web vale para todo ese sitio.
        En las reglas, <code>*</code> vale cualquier texto y <code>?</code> un carácter.
      </p>
      {KINDS.map((k) => (
        <RuleList
          key={k.kind}
          {...k}
          rules={permissions[k.kind] ?? []}
          onChange={(rules) => update({ permissions: { ...permissions, [k.kind]: rules } })}
        />
      ))}
    </section>
  );
}
