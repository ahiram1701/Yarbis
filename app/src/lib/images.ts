/** Lee una imagen del usuario y la reduce a `px`×`px` (recorte cuadrado centrado). */
export async function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("No pude leer la imagen"));
    img.src = src;
  });
}

export function drawCover(ctx: CanvasRenderingContext2D, image: HTMLImageElement, x: number, y: number, size: number) {
  const side = Math.min(image.naturalWidth, image.naturalHeight);
  ctx.drawImage(image, (image.naturalWidth - side) / 2, (image.naturalHeight - side) / 2, side, side, x, y, size, size);
}

export async function shrinkImage(file: File, px: number, type: "image/webp" | "image/png" = "image/webp"): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const image = await loadImage(url);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = px;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Sin canvas");
    drawCover(ctx, image, 0, 0, px);
    const out = canvas.toDataURL(type, 0.85);
    return out.startsWith(`data:${type}`) ? out : canvas.toDataURL("image/png");
  } finally {
    URL.revokeObjectURL(url);
  }
}
