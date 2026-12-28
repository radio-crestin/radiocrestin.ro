// Where the children are on the hill. Pure: the drawing is in figures.ts.
//
// Positions are in the drawing's own units: hill-dark.svg and hill-light.svg, 1350 x 330, from its top left corner.

export const SCENE_WIDTH = 1350;
export const SCENE_HEIGHT = 330;

const TOP = 1262;
const BOTTOM = 858;
// The hill is a ridge with a face below it: children climb along the ridge and slide down on the face
const FACE = 15;
const RIDGE = 2;

const SLIDE = 8.5;
const REST = 1.5;
/** Seconds from one ride of a child to the next */
export const CYCLE = 33;

/** The ridge of the hill, as drawn in the SVGs: change one with the other */
export const hillY = (x: number): number => {
  const u = Math.min(1, Math.max(0, (x - 800) / 480));
  return 304 - 126 * u * u * (3 - 2 * u);
};

export interface SledderPlace {
  x: number;
  y: number;
  /** The slope under them, in radians */
  angle: number;
  /** 1 looks to the right (climbing), -1 to the left (sliding) */
  facing: 1 | -1;
  climbing: boolean;
  /** 0 at rest, 1 at the fastest part of the ride */
  speed: number;
}

const clamp = (v: number) => Math.min(1, Math.max(0, v));

/** Child `index` (0-3) at `time` seconds: slides down, rests, walks back up, and again */
export function sledderAt(index: number, time: number): SledderPlace {
  const u = (((time + 16 - index * 8.2) % CYCLE) + CYCLE) % CYCLE;
  const end = BOTTOM + index * 17;
  let x = end;
  let off = FACE;
  let speed = 0;
  const climbing = u >= SLIDE + REST;
  if (u < SLIDE) {
    const q = u / SLIDE;
    x = TOP + (end - TOP) * (q < 0.5 ? 2 * q * q : 1 - 2 * (1 - q) ** 2);
    speed = Math.sin(q * Math.PI);
  } else if (climbing) {
    const q = (u - SLIDE - REST) / (CYCLE - SLIDE - REST);
    x = end + (TOP - end) * q;
    off = FACE - (FACE - RIDGE) * (clamp(q * 6) - clamp((q - 0.92) / 0.08));
  }
  return {
    x,
    y: hillY(x) + off,
    angle: Math.atan2(hillY(x + 8) - hillY(x - 8), 16),
    facing: climbing ? 1 : -1,
    climbing,
    speed,
  };
}
