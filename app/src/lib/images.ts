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

/**
 * Reduce una foto (sin recortar) para usarla de fondo: lado mayor <= `maxSide`, WebP
 * (o JPEG si el navegador no sabe hacer WebP, como Safari antiguo) y menos de
 * `maxChars` en base64; si no cabe, baja la calidad y luego el tamano.
 */
export async function fitImage(file: File, maxSide = 1600, maxChars = 680_000): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const image = await loadImage(url);
    let side = maxSide;
    for (let attempt = 0; attempt < 8; attempt++) {
      const scale = Math.min(1, side / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("Sin canvas");
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      for (const quality of [0.82, 0.7, 0.58]) {
        let out = canvas.toDataURL("image/webp", quality);
        if (!out.startsWith("data:image/webp")) out = canvas.toDataURL("image/jpeg", quality);
        if (out.length <= maxChars) return out;
      }
      side = Math.round(side * 0.75);
    }
    throw new Error("La imagen es demasiado grande");
  } finally {
    URL.revokeObjectURL(url);
  }
}
