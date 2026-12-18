import { describe, expect, it } from "vitest";
import { OPENAI_IMAGE_MODELS, isImageModel, isSttModel, isTtsModel, mergeChoices } from "./model-choices";

describe("listas de modelos", () => {
  it("reconoce modelos de imagen, transcripcion y voz por su nombre", () => {
    expect(["gpt-image-1", "dall-e-3", "black-forest-labs/FLUX.1-schnell", "gpt-4o"].filter(isImageModel)).toEqual([
      "gpt-image-1",
      "dall-e-3",
      "black-forest-labs/FLUX.1-schnell",
    ]);
    expect(isSttModel("whisper-large-v3-turbo") && isSttModel("gpt-4o-transcribe")).toBe(true);
    expect(isTtsModel("gpt-4o-mini-tts") && !isTtsModel("gpt-4o-transcribe")).toBe(true);
  });

  it("une las conocidas con las del proveedor sin repetir", () => {
    const merged = mergeChoices(OPENAI_IMAGE_MODELS, ["dall-e-3", "zeta-image", "alpha-image"]);
    expect(merged.map((c) => c.value)).toEqual([...OPENAI_IMAGE_MODELS.map((c) => c.value), "alpha-image", "zeta-image"]);
    expect(merged.find((c) => c.value === "dall-e-3")?.label).toContain("OpenAI");
  });
});
