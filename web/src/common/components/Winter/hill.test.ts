import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const read = (file: string) => readFileSync(path.join(__dirname, file), "utf8");
const places = [
  ...read("hill.svg").matchAll(
    /<g transform="translate\((\d+) (\d+)\)( scale)?/g,
  ),
].map(([, x, y, scale]) => ({ x: +x, y: +y, cabin: Boolean(scale) }));

describe("the hill's drawing", () => {
  it("shows a cabin and a snowman on phones too, which show its right part", () => {
    for (const cabin of [true, false])
      expect(
        places.some(
          (p) =>
            p.cabin === cabin &&
            p.x > 1350 - 320 / 0.66 + 36 &&
            p.x < 1350 - 36,
        ),
      ).toBe(true);
  });

  it("has its cabins where the worker lights their windows", () => {
    const lit = read("scene.worker.ts").match(
      /const CABINS = \[([^\]]+)\]/,
    )![1];
    const cabins = [...lit.matchAll(/x: (\d+), y: (\d+)/g)].map((m) => ({
      x: +m[1],
      y: +m[2],
    }));
    expect(cabins).toEqual(
      places.filter((p) => p.cabin).map(({ x, y }) => ({ x, y })),
    );
  });
});
