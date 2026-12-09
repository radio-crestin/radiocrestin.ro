// The logo editor's framing, without the browser: how big the picture is drawn and how far it may move
// in the square, and which chosen files can't be a logo.

/** The square the user frames, in layout units (the saved logo is drawn larger). */
export const VIEW = 320;
export const MAX_ZOOM = 4;

/** A picture's own size, as an <img> has it. */
export type Size = { naturalWidth: number; naturalHeight: number };

export type Background = "transparent" | "white" | "black";
export const BACKGROUNDS: Background[] = ["transparent", "white", "black"];

export interface Frame {
  rotation: 0 | 90 | 180 | 270;
  /** 0 shows the whole picture, 1 the most zoomed in. */
  zoom: number;
  x: number;
  y: number;
  background: Background;
}

export const START: Frame = { rotation: 0, zoom: -1, x: 0, y: 0, background: "transparent" };

export function turned(image: Size, rotation: Frame["rotation"]) {
  const sideways = rotation % 180 !== 0;
  return { w: sideways ? image.naturalHeight : image.naturalWidth, h: sideways ? image.naturalWidth : image.naturalHeight };
}

/** Layout units per image pixel: from the whole picture in view (zoom 0) to 4× filling it (zoom 1). */
export function scaleOf(image: Size, frame: Frame): number {
  const { w, h } = turned(image, frame.rotation);
  const whole = VIEW / Math.max(w, h);
  const most = (VIEW / Math.min(w, h)) * MAX_ZOOM;
  return whole * Math.pow(most / whole, frame.zoom);
}

/** The zoom at which the picture just fills the square, which is where a new picture starts. */
export function fillingZoom(image: Size, rotation: Frame["rotation"]): number {
  const { w, h } = turned(image, rotation);
  const whole = VIEW / Math.max(w, h);
  const fills = VIEW / Math.min(w, h);
  return Math.log(fills / whole) / Math.log((fills * MAX_ZOOM) / whole);
}

/** Keeps the picture's edges outside the square when it is bigger, and inside it when smaller. */
export function clamped(image: Size, frame: Frame): Frame {
  const scale = scaleOf(image, frame);
  const { w, h } = turned(image, frame.rotation);
  const limitX = Math.abs(w * scale - VIEW) / 2;
  const limitY = Math.abs(h * scale - VIEW) / 2;
  return {
    ...frame,
    x: Math.max(-limitX, Math.min(limitX, frame.x)),
    y: Math.max(-limitY, Math.min(limitY, frame.y)),
  };
}

export const MAX_FILE_BYTES = 20 * 1024 * 1024;
export const MIN_SIDE = 200;

/** Why a chosen file can't be a logo, or null. Checks only what the browser can see before opening it. */
export function fileProblem(file: File): "not_image" | "too_large" | null {
  if (!file.type.startsWith("image/") || file.type === "image/svg+xml") return "not_image";
  if (file.size > MAX_FILE_BYTES) return "too_large";
  return null;
}
