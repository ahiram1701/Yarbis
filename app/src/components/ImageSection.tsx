import type { ImageSettings, Settings } from "../api/types";

/** Ajustes → Imágenes: con qué genera Yarbis las imágenes. */
export function ImageSection({ settings, update }: { settings: Settings; update: (patch: Partial<Settings>) => void }) {
  const images = settings.images;
  const set = (patch: Partial<ImageSettings>) => update({ images: { ...images, ...patch } });
  const cloud = settings.providers.filter((p) => p.kind === "openai_compat");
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
      {(images.backend === "auto" || images.backend === "comfyui") && (
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="field">
            <span>URL de ComfyUI</span>
            <input className="input" aria-label="URL de ComfyUI" value={images.comfyui_url} onChange={(e) => set({ comfyui_url: e.target.value.trim() })} />
          </label>
          <label className="field">
            <span>Modelo de ComfyUI (vacío = el primero)</span>
            <input className="input" aria-label="Modelo de ComfyUI" placeholder="sd_xl_base_1.0.safetensors" value={images.comfyui_checkpoint} onChange={(e) => set({ comfyui_checkpoint: e.target.value.trim() })} />
          </label>
        </div>
      )}
      {(images.backend === "auto" || images.backend === "openai") && (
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
          <label className="field">
            <span>Modelo</span>
            <input className="input" aria-label="Modelo de imágenes" value={images.model} onChange={(e) => set({ model: e.target.value.trim() })} />
          </label>
        </div>
      )}
      {images.backend === "puter" && (
        <label className="field">
          <span>Modelo de Puter (vacío = el predeterminado). Vuelve a desplegar la pasarela si es de antes de esta versión.</span>
          <input className="input" aria-label="Modelo de imágenes de Puter" value={images.puter_model} onChange={(e) => set({ puter_model: e.target.value.trim() })} />
        </label>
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
