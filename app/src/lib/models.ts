import type { ModelInfo, ProviderModels } from "../api/types";

export interface ModelChoice {
  provider: string;
  model: string;
}

/** Filtra por texto (en el id del modelo o en el nombre del proveedor). */
export function filterGroups(groups: ProviderModels[], query: string): ProviderModels[] {
  const q = query.trim().toLowerCase();
  if (!q) return groups;
  return groups
    .map((g) => {
      const providerMatch = g.label.toLowerCase().includes(q) || g.provider.toLowerCase().includes(q);
      return { ...g, models: providerMatch ? g.models : g.models.filter((m) => m.id.toLowerCase().includes(q)) };
    })
    .filter((g) => g.models.length > 0 || (g.error !== null && !q));
}

/** Opciones planas (para moverse con las flechas). */
export function flatChoices(groups: ProviderModels[]): ModelChoice[] {
  return groups.flatMap((g) => g.models.map((m) => ({ provider: g.provider, model: m.id })));
}

export function isCloudModel(model: ModelInfo): boolean {
  return model.id.endsWith(":cloud") || model.id.endsWith("-cloud");
}

/** Insignias cortas: "8.2B", "5.2 GB", "nube", "herramientas", "vision". */
export function badges(model: ModelInfo): string[] {
  const out: string[] = [];
  if (model.parameters) out.push(model.parameters);
  if (isCloudModel(model)) out.push("nube");
  else if (model.size && model.size > 50_000_000) out.push(`${(model.size / 1e9).toFixed(1)} GB`);
  if (model.vision) out.push("vision");
  return out;
}

export function sameChoice(a: ModelChoice | null | undefined, b: ModelChoice | null | undefined): boolean {
  return !!a && !!b && a.provider === b.provider && a.model === b.model;
}
