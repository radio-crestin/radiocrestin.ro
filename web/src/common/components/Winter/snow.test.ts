import { describe, expect, it } from "vitest";

import { FASTEST, flakeCount, moveSnow, newFlake } from "./snow";

const WIDTH = 1350;
const HEIGHT = 652;
const TICK = 1 / 10;

describe("the falling snow", () => {
  it("is gentle: every flake sinks, slowly, and none jumps in view", () => {
    const flakes = Array.from({ length: 300 }, () =>
      newFlake(WIDTH, HEIGHT, false),
    );
    let fastest = 0;
    let slowestFall = Infinity;
    let jumpsInView = 0;
    for (let t = 0; t < 120; t += TICK) {
      const before = flakes.map((f) => ({ x: f.x, y: f.y }));
      moveSnow(flakes, t, TICK, WIDTH, HEIGHT);
      flakes.forEach((f, i) => {
        const { x, y } = before[i];
        const moved = Math.hypot(f.x - x, f.y - y);
        // Back to the top or to the other side
        if (moved > 100) {
          if (y < HEIGHT && x > 0 && x < WIDTH) jumpsInView++;
          return;
        }
        fastest = Math.max(fastest, moved / TICK);
        slowestFall = Math.min(slowestFall, (f.y - y) / TICK);
      });
    }
    expect(jumpsInView).toBe(0);
    expect(fastest).toBeLessThan(FASTEST);
    expect(slowestFall).toBeGreaterThan(0);
  });

  it("stays light on a huge screen and is still there on a small one", () => {
    expect(flakeCount(3840, 2160)).toBeLessThanOrEqual(110);
    expect(flakeCount(320, 600)).toBeGreaterThanOrEqual(45);
  });
});
