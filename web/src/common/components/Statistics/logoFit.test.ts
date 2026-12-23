import { describe, expect, it } from "vitest";
import { fitInCircle } from "./logoFit";

const SIDE = 40;
const logo = (colourAt: (x: number, y: number) => number) => {
  const pixels = new Uint8ClampedArray(SIDE * SIDE * 4);
  for (let y = 0; y < SIDE; y++)
    for (let x = 0; x < SIDE; x++) pixels.set(Array(3).fill(colourAt(x, y)).concat(255), (y * SIDE + x) * 4);
  return pixels;
};

describe("fitInCircle", () => {
  it("fits a wide drawing on white into the circle, centred", () => {
    const fit = fitInCircle(logo((x, y) => (x >= 4 && x < 36 && y >= 10 && y < 18 ? 0 : 255)), SIDE)!;
    expect(fit.background).toBe("rgb(255, 255, 255)");
    // The drawing's far corner stays within the circle's 0.5
    expect((Math.hypot(16, 4) / SIDE) * fit.width).toBeLessThan(0.45);
    expect(fit.left + (20 / SIDE) * fit.width).toBeCloseTo(0.5);
    expect(fit.top + (14 / SIDE) * fit.width).toBeCloseTo(0.5);
  });

  it("leaves a picture that fills its square, and an empty one, as they are", () => {
    expect(fitInCircle(logo((x, y) => (x * 37 + y * 91) % 256), SIDE)).toBeNull();
    expect(fitInCircle(logo(() => 255), SIDE)).toBeNull();
  });
});
