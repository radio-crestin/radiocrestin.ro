/** How a square logo sits in a round frame, in parts of the frame's width. */
export interface ILogoFit {
  /** The logo's own flat colour, for the rest of the frame. */
  background: string;
  width: number;
  left: number;
  top: number;
}

const SIDE = 96;

/**
 * A logo drawn on a flat colour is scaled so that all of its drawing fits the
 * circle, on a disc of that colour; null for a picture that fills its square,
 * which the circle simply crops.
 */
export const fitInCircle = (pixels: Uint8ClampedArray, side: number): ILogoFit | null => {
  const at = (x: number, y: number) => (y * side + x) * 4;
  const corner = at(3, 3);
  const difference = (i: number) =>
    Math.hypot(pixels[i] - pixels[corner], pixels[i + 1] - pixels[corner + 1], pixels[i + 2] - pixels[corner + 2]);
  const isDark = pixels[corner] + pixels[corner + 1] + pixels[corner + 2] < 150;

  let flat = 0;
  let edge = 0;
  for (let k = 2; k < side - 2; k++) {
    for (const i of [at(2, k), at(side - 3, k), at(k, 2), at(k, side - 3)]) {
      edge += 1;
      if (difference(i) < (isDark ? 48 : 16)) flat += 1;
    }
  }
  if (flat / edge <= 0.8) return null;

  const drawn: [number, number][] = [];
  for (let y = 2; y < side - 2; y++) {
    for (let x = 2; x < side - 2; x++) if (difference(at(x, y)) > 60) drawn.push([x + 0.5, y + 0.5]);
  }
  if (!drawn.length) return null;
  const middle = (axis: 0 | 1) => {
    const values = drawn.map((point) => point[axis]);
    return (values.reduce((a, b) => Math.min(a, b)) + values.reduce((a, b) => Math.max(a, b))) / 2;
  };
  const [x, y] = [middle(0), middle(1)];
  const furthest = drawn.reduce((far, point) => Math.max(far, Math.hypot(point[0] - x, point[1] - y)), 1);
  // Frame widths per pixel of the logo, and never more than half as large again
  const scale = Math.min(0.43 / furthest, 1.5 / side);
  return {
    background: `rgb(${pixels[corner]}, ${pixels[corner + 1]}, ${pixels[corner + 2]})`,
    width: scale * side,
    left: 0.5 - x * scale,
    top: 0.5 - y * scale,
  };
};

const known = new Map<string, ILogoFit | null>();

/** `fitInCircle` for a loaded image; null also for one from another site, whose pixels can't be read. */
export const logoFit = (image: HTMLImageElement): ILogoFit | null => {
  const source = image.getAttribute("src") ?? "";
  const before = known.get(source);
  if (before !== undefined) return before;
  let fit: ILogoFit | null = null;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = SIDE;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    context?.drawImage(image, 0, 0, SIDE, SIDE);
    const pixels = context?.getImageData(0, 0, SIDE, SIDE).data;
    fit = pixels ? fitInCircle(pixels, SIDE) : null;
  } catch {
    // Another site's image: cropped as it is
  }
  known.set(source, fit);
  return fit;
};
