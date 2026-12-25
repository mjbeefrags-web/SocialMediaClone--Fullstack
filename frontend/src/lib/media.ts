/** Photo and video preparation that happens in the browser before uploading. */

export const ACCEPT = "image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm,video/quicktime";
export const isVideo = (file: Blob) => file.type.startsWith("video/");

export const SHAPES = [
  { id: "original", label: "Original", ratio: null },
  { id: "square", label: "Square", ratio: 1 },
  { id: "tall", label: "Tall", ratio: 3 / 4 },
  { id: "wide", label: "Wide", ratio: 16 / 9 },
] as const;
export type Shape = (typeof SHAPES)[number]["id"];

export const LOOKS = [
  { id: "none", label: "Natural", css: "none" },
  { id: "moonlit", label: "Moonlit", css: "saturate(.75) brightness(1.04) contrast(1.08) hue-rotate(-12deg)" },
  { id: "ember", label: "Ember", css: "sepia(.32) saturate(1.35) contrast(1.04)" },
  { id: "lamplight", label: "Lamplight", css: "sepia(.18) brightness(1.1) saturate(1.1)" },
  { id: "ink", label: "Ink", css: "grayscale(1) contrast(1.18)" },
  { id: "neon", label: "Neon", css: "saturate(1.65) contrast(1.1)" },
] as const;
export type Look = (typeof LOOKS)[number]["id"];

export const canUseLooks = "filter" in CanvasRenderingContext2D.prototype;

const toBlob = (canvas: HTMLCanvasElement) =>
  new Promise<Blob>((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("That photo can't be edited."))), "image/jpeg", 0.92),
  );

/** Applies the chosen shape and look. Untouched photos are uploaded as they are. */
export async function editPhoto(file: File, shape: Shape, look: Look): Promise<Blob> {
  const ratio = SHAPES.find((s) => s.id === shape)!.ratio;
  if (!ratio && look === "none") return file;
  const image = await createImageBitmap(file);
  let { width, height } = image;
  if (ratio) {
    if (width / height > ratio) width = height * ratio;
    else height = width / ratio;
  }
  const scale = Math.min(1, 1600 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const context = canvas.getContext("2d")!;
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (canUseLooks) context.filter = LOOKS.find((l) => l.id === look)!.css;
  context.drawImage(
    image, (image.width - width) / 2, (image.height - height) / 2, width, height, 0, 0, canvas.width, canvas.height,
  );
  image.close();
  return toBlob(canvas);
}

/** Grabs an early frame to use as the video's cover. Returns null if the browser can't play it. */
export function videoCover(file: File): Promise<Blob | null> {
  return new Promise((resolve) => {
    const video = document.createElement("video");
    const url = URL.createObjectURL(file);
    const finish = (blob: Blob | null) => {
      window.clearTimeout(timer);
      URL.revokeObjectURL(url);
      resolve(blob);
    };
    const timer = window.setTimeout(() => finish(null), 8000);
    video.muted = true;
    video.playsInline = true;
    video.preload = "auto";
    video.onerror = () => finish(null);
    video.onloadeddata = () => {
      video.currentTime = Math.min(0.5, (video.duration || 1) / 2);
    };
    video.onseeked = () => {
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext("2d")!.drawImage(video, 0, 0);
      toBlob(canvas).then(finish, () => finish(null));
    };
    video.src = url;
  });
}
