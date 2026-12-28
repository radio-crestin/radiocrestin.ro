// The falling snow of the winter header. Pure: scene.worker.ts draws it.
//
// The owner wants it gentle: small, faint flakes that sink slowly, with no gusts.

export interface Flake {
  x: number;
  y: number;
  r: number;
  fall: number;
  drift: number;
  alpha: number;
  sway: number;
  phase: number;
}

/** The fastest a flake ever moves, in pixels a second */
export const FASTEST = 20;
// How far outside the sky a flake starts and ends, so none appears or vanishes in view
const EDGE = 20;

const between = (a: number, b: number) => a + Math.random() * (b - a);

export const flakeCount = (width: number, height: number) =>
  Math.round(Math.min(110, Math.max(45, (width * height) / 8000)));

/** A new flake: at the top, or anywhere when the sky is first filled */
export function newFlake(
  width: number,
  height: number,
  fromTop: boolean,
): Flake {
  // Most are far away: small, faint and slow
  const depth = Math.random() ** 1.9;
  return {
    x: between(-EDGE, width + EDGE),
    y: fromTop ? -EDGE : between(-EDGE, height),
    r: 0.8 + depth * 2,
    fall: 5 + depth * 9,
    drift: 1.5 + depth * 4,
    alpha: 0.25 + depth * 0.5,
    sway: between(0.15, 0.4),
    phase: between(0, Math.PI * 2),
  };
}

/** Slow swells, -1 to 1 */
export const wind = (t: number) =>
  Math.sin(t * 0.07) * 0.5 + Math.sin(t * 0.031 + 2) * 0.5;

/** Moves the flakes by `dt` seconds; one that reached the ground starts again at the top */
export function moveSnow(
  flakes: Flake[],
  time: number,
  dt: number,
  width: number,
  height: number,
) {
  const w = wind(time);
  flakes.forEach((f, i) => {
    f.y += f.fall * dt;
    f.x += (w * f.drift + Math.sin(time * f.sway + f.phase) * 3) * dt;
    if (f.y > height + EDGE) flakes[i] = newFlake(width, height, true);
    else if (f.x < -EDGE) f.x += width + EDGE * 2;
    else if (f.x > width + EDGE) f.x -= width + EDGE * 2;
  });
}
