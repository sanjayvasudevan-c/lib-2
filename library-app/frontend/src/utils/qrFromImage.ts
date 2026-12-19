/** Web only: reads a QR code out of a video frame or a picked photo, with jsQR on a canvas. */
import jsQR from 'jsqr';

const MAX_SIDE = 1024; // enough for a label in a phone photo, and quick

export function decodeFrame(source: CanvasImageSource, width: number, height: number): string | null {
  if (!width || !height) return null;
  const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
  const w = Math.round(width * scale);
  const h = Math.round(height * scale);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.drawImage(source, 0, 0, w, h);
  return jsQR(ctx.getImageData(0, 0, w, h).data, w, h)?.data || null;
}

export async function decodeImageFile(file: Blob): Promise<string | null> {
  try {
    const bitmap = await createImageBitmap(file);
    return decodeFrame(bitmap, bitmap.width, bitmap.height);
  } catch {
    return null;
  }
}
