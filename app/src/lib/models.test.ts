import { describe, expect, it } from "vitest";
import type { ProviderModels } from "../api/types";
import { badges, filterGroups, flatChoices } from "./models";

const m = (id: string, extra: Partial<ProviderModels["models"][number]> = {}) => ({
  id,
  size: null,
  parameters: null,
  quantization: null,
  tools: null,
  vision: null,
  ...extra,
});

const groups: ProviderModels[] = [
  { provider: "ollama", label: "Ollama (local)", error: null, models: [m("qwen3:8b"), m("llava")] },
  { provider: "ollama-cloud", label: "Ollama Cloud", error: "no responde", models: [] },
  { provider: "puter", label: "Puter", error: null, models: [m("gpt-5-mini")] },
];

describe("modelos", () => {
  it("sin busqueda muestra todo, incluidos los proveedores con error", () => {
    expect(filterGroups(groups, "")).toHaveLength(3);
  });

  it("filtra por modelo o por proveedor", () => {
    expect(flatChoices(filterGroups(groups, "QWEN"))).toEqual([{ provider: "ollama", model: "qwen3:8b" }]);
    expect(flatChoices(filterGroups(groups, "puter"))).toEqual([{ provider: "puter", model: "gpt-5-mini" }]);
    expect(filterGroups(groups, "nada")).toEqual([]);
  });

  it("insignias: parametros, tamano local o nube, vision", () => {
    expect(badges(m("qwen3:8b", { parameters: "8.2B", size: 5_200_000_000 }))).toEqual(["8.2B", "5.2 GB"]);
    expect(badges(m("deepseek:cloud", { size: 326, vision: true }))).toEqual(["nube", "vision"]);
  });
});
