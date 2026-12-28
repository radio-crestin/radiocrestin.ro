import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { SLEDS } from "./figures";
import { CYCLE, hillY, sledderAt } from "./sledding";

const TICK = 1 / 30;
const everyFrame = (check: (index: number, time: number) => void) => {
  for (let i = 0; i < SLEDS.length; i++)
    for (let t = 0; t < CYCLE * 2; t += TICK) check(i, t);
};

describe("the children on the hill", () => {
  it("stay on the hill and never jump, not even from one ride to the next", () => {
    everyFrame((i, t) => {
      const a = sledderAt(i, t);
      const b = sledderAt(i, t + TICK);
      expect(a.y - hillY(a.x)).toBeGreaterThan(-0.001);
      expect(a.y - hillY(a.x)).toBeLessThan(15.001);
      expect(Math.hypot(b.x - a.x, b.y - a.y)).toBeLessThan(5);
    });
  });

  it("slide down looking down and climb looking up", () => {
    everyFrame((i, t) => {
      const a = sledderAt(i, t);
      const b = sledderAt(i, t + TICK);
      if (a.climbing !== b.climbing) return;
      expect((b.x - a.x) * a.facing).toBeGreaterThanOrEqual(0);
      expect(a.facing).toBe(a.climbing ? 1 : -1);
    });
  });

  it("are all in view on phones, which show the drawing's right part", () => {
    everyFrame((i, t) =>
      expect(sledderAt(i, t).x).toBeGreaterThan(1350 - 360 / 0.66 + 30),
    );
  });

  it.each(["dark", "light"])(
    "the %s drawing shows a cabin and a snowman on phones too",
    (theme) => {
      const svg = readFileSync(
        path.join(__dirname, `hill-${theme}.svg`),
        "utf8",
      );
      const places = [
        ...svg.matchAll(/<g transform="translate\((\d+) \d+\)( scale)?/g),
      ].map(([, x, scale]) => ({ x: +x, cabin: Boolean(scale) }));
      for (const cabin of [true, false])
        expect(
          places.some(
            (p) =>
              p.cabin === cabin &&
              p.x > 1350 - 320 / 0.66 + 36 &&
              p.x < 1350 - 36,
          ),
        ).toBe(true);
    },
  );

  it.each(["dark", "light"])("the %s drawing has the same ridge", (theme) => {
    const svg = readFileSync(path.join(__dirname, `hill-${theme}.svg`), "utf8");
    const ridge = svg.match(
      /<path d="M-20 332([^"]+)V332Z" fill="url\(#c\)"/,
    )![1];
    const points = [...ridge.matchAll(/L(-?[\d.]+) (-?[\d.]+)/g)].map((m) => [
      +m[1],
      +m[2],
    ]);
    expect(points.length).toBeGreaterThan(50);
    for (const [x, y] of points)
      expect(Math.abs(y - hillY(x))).toBeLessThan(0.1);
  });
});
