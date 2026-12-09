import { describe, expect, it } from "vitest";
import { START, VIEW, clamped, fileProblem, fillingZoom, scaleOf, type Frame } from "./artworkFrame";

const wide = { naturalWidth: 1600, naturalHeight: 900 };
const square = { naturalWidth: 1000, naturalHeight: 1000 };
const frame = (over: Partial<Frame>): Frame => ({ ...START, zoom: 0, ...over });

describe("framing a picture in the square", () => {
  it("starts with the picture just filling the square", () => {
    expect(fillingZoom(square, 0)).toBe(0);
    const zoom = fillingZoom(wide, 0);
    expect(scaleOf(wide, frame({ zoom })) * wide.naturalHeight).toBeCloseTo(VIEW);
  });

  it("zoom 0 shows the whole picture; zoom 1 is four times filling it", () => {
    expect(scaleOf(wide, frame({ zoom: 0 })) * wide.naturalWidth).toBeCloseTo(VIEW);
    expect(scaleOf(wide, frame({ zoom: 1 })) * wide.naturalHeight).toBeCloseTo(VIEW * 4);
  });

  it("keeps a bigger picture's edges outside the square", () => {
    const zoom = fillingZoom(wide, 0);
    const overflow = (VIEW * (1600 / 900) - VIEW) / 2;
    expect(clamped(wide, frame({ zoom, x: 999, y: 50 }))).toMatchObject({ x: overflow, y: 0 });
  });

  it("keeps a smaller picture inside the square", () => {
    const inside = (VIEW - VIEW * (900 / 1600)) / 2;
    expect(clamped(wide, frame({ zoom: 0, x: 10, y: -999 }))).toMatchObject({ x: 0, y: -inside });
  });

  it("swaps the sides when turned a quarter", () => {
    const zoom = fillingZoom(wide, 90);
    expect(clamped(wide, frame({ rotation: 90, zoom, x: 999, y: 999 })).x).toBe(0);
  });
});

describe("which files can be a logo", () => {
  const file = (type: string, size = 1000) => ({ type, size }) as File;
  it("takes pictures and refuses the rest", () => {
    expect(fileProblem(file("image/png"))).toBeNull();
    expect(fileProblem(file("image/svg+xml"))).toBe("not_image");
    expect(fileProblem(file("application/pdf"))).toBe("not_image");
    expect(fileProblem(file("image/jpeg", 30 * 1024 * 1024))).toBe("too_large");
  });
});
