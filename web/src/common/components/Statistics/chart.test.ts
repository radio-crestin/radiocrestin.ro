import { describe, expect, it } from "vitest";
import { romanianHour, scaleSteps, smoothPath } from "./chart";

describe("scaleSteps", () => {
  it("ends just above the largest value, in round steps", () => {
    expect(scaleSteps(1402)).toEqual([500, 1000, 1500]);
    expect(scaleSteps(1500)).toEqual([500, 1000, 1500]);
    expect(scaleSteps(740)).toEqual([250, 500, 750]);
  });

  it("counts whole listeners on a quiet scale, and survives an empty one", () => {
    expect(scaleSteps(2)).toEqual([1, 2]);
    expect(scaleSteps(0)).toEqual([1]);
  });
});

describe("smoothPath", () => {
  it("passes through every point", () => {
    const path = smoothPath([{ x: 0, y: 10 }, { x: 3, y: 4 }, { x: 6, y: 8 }]);
    expect(path.startsWith("M0,10C")).toBe(true);
    expect(path).toContain(" 3,4C");
    expect(path.endsWith(" 6,8")).toBe(true);
  });

  it("never leaves the range of its points", () => {
    const ys = [0, 0, 100, 100, 5, 60];
    const path = smoothPath(ys.map((y, i) => ({ x: i * 10, y })));
    const drawn = [...path.matchAll(/,(-?[\d.]+)/g)].map((m) => Number(m[1]));
    expect(Math.min(...drawn)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...drawn)).toBeLessThanOrEqual(100);
  });
});

describe("romanianHour", () => {
  it("reads the clock there, whatever the visitor's", () => {
    expect(romanianHour(new Date("2026-12-23T16:30:00Z"))).toBe(18.5);
    expect(romanianHour(new Date("2026-07-01T21:00:00Z"))).toBe(0);
  });
});
