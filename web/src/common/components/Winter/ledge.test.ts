import { describe, expect, it } from "vitest";

import { Ledge } from "./ledge";

const total = (l: Ledge) => l.heights.reduce((a, b) => a + b, 0);
const button = () => new Ledge(206, 46, 23, 3);

describe("the snow on a button", () => {
  it("builds up slowly and stops at its limit", () => {
    const ledge = button();
    expect(total(ledge)).toBe(0);
    let before = 0;
    for (let i = 0; i < 2000; i++) {
      ledge.grow(0.05);
      ledge.land((i * 37) % 206, 3);
      expect(total(ledge)).toBeGreaterThanOrEqual(before);
      before = total(ledge);
    }
    expect(Math.max(...ledge.heights)).toBeGreaterThan(ledge.max * 0.7);
    expect(Math.max(...ledge.heights)).toBeLessThanOrEqual(ledge.max);
  });

  it("lies where the flake landed", () => {
    const ledge = button();
    ledge.land(100, 3);
    expect(ledge.surfaceAt(100)).toBeLessThan(0);
    expect(ledge.surfaceAt(160)).toBe(0);
  });

  it("falls off when touched, the crumbs disappear, and it builds up again", () => {
    const ledge = button();
    ledge.grow(20);
    const full = total(ledge);
    ledge.shake(() => 0.5);
    expect(total(ledge)).toBeLessThan(full * 0.2);
    expect(ledge.crumbs.length).toBeGreaterThan(20);
    for (let t = 0; t < 1.2; t += 1 / 30) ledge.fall(1 / 30);
    expect(ledge.crumbs).toHaveLength(0);
    ledge.grow(20);
    expect(total(ledge)).toBeCloseTo(full, 1);
  });

  it("a button without rounded corners, or a very small one, is fine too", () => {
    for (const ledge of [
      new Ledge(120, 40, 0),
      new Ledge(3, 3, 1.5),
      new Ledge(300, 400, 26),
    ]) {
      ledge.grow(50);
      ledge.land(ledge.width, 4);
      expect([...ledge.heights].every((h) => h >= 0 && h <= ledge.max)).toBe(
        true,
      );
    }
  });
});
