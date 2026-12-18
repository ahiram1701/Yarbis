import type { ApiClient } from "../api/client";
import type { ImageSettings, Settings } from "../api/types";
import { OPENAI_IMAGE_MODELS, PUTER_IMAGE_MODELS, isImageModel, mergeChoices, useRemoteList } from "../lib/model-choices";
import { ChoiceInput } from "./ChoiceInput";

/** Ajustes → Imágenes: con qué genera Yarbis las imágenes. */
export function ImageSection({ api, settings, update }: { api: ApiClient; settings: Settings; update: (patch: Partial<Settings>) => void }) {
  const images = settings.images;
  const set = (patch: Partial<ImageSettings>) => update({ images: { ...images, ...patch } });
  const cloud = settings.providers.filter((p) => p.kind === "openai_compat");
  // El proveedor elegido o, como hace el motor, el primero que no sea Ollama.
  const providerId = images.provider || cloud.find((p) => !p.base_url.includes("ollama"))?.id || "";
  const useComfy = images.backend === "auto" || images.backend === "comfyui";
  const useOpenai = images.backend === "auto" || images.backend === "openai";

  const checkpoints = useRemoteList(useComfy ? () => api.comfyCheckpoints(images.comfyui_url) : null, [useComfy, images.comfyui_url]);
  const providerModels = useRemoteList(
    useOpenai && providerId ? () => api.listModels(providerId).then((list) => list.map((m) => m.id).filter(isImageModel)) : null,
    [useOpenai, providerId],
  );

  return (
    <section className="space-y-4">
      <h2 className="section-title">Imágenes</h2>
      <p className="text-sm text-muted">
        Pide «dibuja…» o «crea una imagen de…» y aparece en el chat; también puede editar una imagen que adjuntes.
      </p>
      <label className="field">
        <span>Generador</span>
        <select className="input" aria-label="Generador de imágenes" value={images.backend} onChange={(e) => set({ backend: e.target.value as ImageSettings["backend"] })}>
          <option value="auto">Automático (ComfyUI si está abierto; si no, la nube)</option>
          <option value="comfyui">ComfyUI en tu equipo (gratis y privado)</option>
          <option value="openai">OpenAI u otro compatible</option>
          <option value="puter">Puter (tu cuenta de Puter)</option>
        </select>
      </label>
      {useComfy && (
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="field">
            <span>URL de ComfyUI</span>
            <input className="input" aria-label="URL de ComfyUI" value={images.comfyui_url} onChange={(e) => set({ comfyui_url: e.target.value.trim() })} />
          </label>
          <div className="field">
            <span>Modelo de ComfyUI</span>
            <ChoiceInput
              label="Modelo de ComfyUI"
              value={images.comfyui_checkpoint}
              empty="El primero instalado"
              choices={checkpoints.items.map((value) => ({ value }))}
              loading={checkpoints.loading}
              onRefresh={checkpoints.refresh}
              error={checkpoints.error ? "ComfyUI no responde: ábrelo para ver sus modelos." : null}
              onChange={(comfyui_checkpoint) => set({ comfyui_checkpoint })}
            />
          </div>
        </div>
      )}
      {useOpenai && (
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="field">
            <span>Proveedor</span>
            <select className="input" aria-label="Proveedor de imágenes" value={images.provider} onChange={(e) => set({ provider: e.target.value })}>
              <option value="">El primero con clave</option>
              {cloud.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label || p.id}
                </option>
              ))}
            </select>
          </label>
          <div className="field">
            <span>Modelo</span>
            <ChoiceInput
              label="Modelo de imágenes"
              value={images.model}
              choices={mergeChoices(OPENAI_IMAGE_MODELS, providerModels.items)}
              loading={providerModels.loading}
              onRefresh={providerId ? providerModels.refresh : undefined}
              onChange={(model) => set({ model })}
            />
          </div>
        </div>
      )}
      {images.backend === "puter" && (
        <div className="field">
          <span>Modelo de Puter. Vuelve a desplegar la pasarela si es de antes de la 2.15.</span>
          <ChoiceInput
            label="Modelo de imágenes de Puter"
            value={images.puter_model}
            empty="El predeterminado de Puter"
            choices={PUTER_IMAGE_MODELS}
            onChange={(puter_model) => set({ puter_model })}
          />
        </div>
      )}
      <label className="field">
        <span>Tamaño por defecto</span>
        <select className="input w-auto" aria-label="Tamaño de las imágenes" value={images.size} onChange={(e) => set({ size: e.target.value })}>
          <option value="1024x1024">Cuadrada (1024×1024)</option>
          <option value="1536x1024">Horizontal (1536×1024)</option>
          <option value="1024x1536">Vertical (1024×1536)</option>
        </select>
      </label>
    </section>
  );
}
