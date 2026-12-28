// Everything that moves in the winter header, drawn in a worker of its own, so it never holds up a tap: falling snow, the
// children on the hill, the star's glow and the smoke. scene.ts tells it what is where.
//
// It must cost little while someone listens for hours, and the browser puts the page together again for every canvas
// that changed. So the sky, as large as the header, is coarse and drawn 10 times a second, enough for what moves this
// slowly; only the children, on a small canvas over their hill, get 20, and the worker sleeps in between. Nothing at
// all runs while scene.ts says stop.

import { drawClimb, drawRide, SLEDS } from "./figures";
import type { Box, ToWorker } from "./scene";
import { SCENE_HEIGHT, SCENE_WIDTH, sledderAt } from "./sledding";
import { type Flake, flakeCount, moveSnow, newFlake, wind } from "./snow";

const TAU = Math.PI * 2;
// A whole number of frames of a 60 Hz and of a 120 Hz screen
const FRAME_MS = 50;
const PHONE = 768;
// As in styles.module.scss: the drawing's size on phones
const PHONE_SCALE = 0.66;
// The sky is drawn on every second frame
const SKY_EVERY = 2;
// The part of the drawing the children's canvas covers, down to its bottom right corner (styles.module.scss, .hill)
const HILL = { x: 780, y: 120 };

// In the drawing's units, as the SVGs have them
const CABINS = [
  { x: 560, y: 312 },
  { x: 1256, y: 305 },
];
const CHIMNEYS = CABINS.map(({ x, y }) => ({ x: x + 14, y: y - 31 }));
const WINDOWS = CABINS.flatMap(({ x, y }) => [
  { x: x - 12, y: y - 7 },
  { x: x + 12, y: y - 7 },
]);

// A deep blue night, where only the star and the windows are warm
const COLOURS = {
  flake: "226,236,255",
  star: "#dfe8ff",
  glow: "255,208,130",
  sledShadow: "rgba(8,16,44,.32)",
};

const between = (a: number, b: number) => a + Math.random() * (b - a);

const softDot = (radius: number, rgb: string, stops: [number, number][]) => {
  const canvas = new OffscreenCanvas(radius * 2, radius * 2);
  const ctx = canvas.getContext("2d")!;
  const fill = ctx.createRadialGradient(
    radius,
    radius,
    0,
    radius,
    radius,
    radius,
  );
  stops.forEach(([at, alpha]) =>
    fill.addColorStop(at, `rgba(${rgb},${alpha})`),
  );
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, radius * 2, radius * 2);
  // A canvas would be copied at every drawImage, for each flake
  return canvas.transferToImageBitmap();
};

type Ctx = OffscreenCanvasRenderingContext2D;
let sky: Ctx | null = null;
let hill: Ctx | null = null;
let width = 0;
let height = 0;
let ratio = 1;
let time = between(0, 60);
let sinceSky = 0;
let frames = 0;
let sincePuff = 0;
let star = { x: 0, y: 0 };
let quiet: Box[] = [];
const flakes: Flake[] = [];
const puffs: { x: number; y: number; age: number; size: number }[] = [];
const stars = Array.from({ length: 46 }, () => ({
  x: Math.random(),
  y: Math.random() ** 1.3 * 0.5,
  r: between(0.5, 1.3),
  speed: between(0.4, 1.4),
  phase: between(0, TAU),
}));

const dot = softDot(16, COLOURS.flake, [
  [0, 1],
  [0.35, 0.95],
  [0.6, 0.45],
  [1, 0],
]);
const glow = softDot(64, COLOURS.glow, [
  [0, 0.9],
  [0.15, 0.5],
  [0.45, 0.14],
  [1, 0],
]);
const puff = softDot(32, COLOURS.flake, [
  [0, 0.5],
  [0.5, 0.22],
  [1, 0],
]);

const moveSky = (dt: number) => {
  moveSnow(flakes, time, dt, width, height);
  const w = wind(time);

  sincePuff += dt;
  if (sincePuff > 0.55) {
    sincePuff = 0;
    for (const chimney of CHIMNEYS)
      puffs.push({ ...chimney, age: 0, size: between(0.8, 1.2) });
  }
  for (let i = puffs.length; i--;) {
    const p = puffs[i];
    p.age += dt / 6;
    p.y -= dt * (14 - p.age * 6);
    p.x += dt * (4 + w * 9) * p.age * 1.6;
    if (p.age >= 1) puffs.splice(i, 1);
  }
};

const drawFlakes = (ctx: Ctx) => {
  for (const f of flakes) {
    let alpha = f.alpha * Math.min(1, Math.max(0, (f.y + 20) / 60));
    // Fainter behind the text
    for (const q of quiet) {
      const inside = Math.min(
        f.x - q.x,
        q.x + q.w - f.x,
        f.y - q.y,
        q.y + q.h - f.y,
      );
      alpha *= 1 - 0.65 * Math.min(1, Math.max(0, inside / 24));
    }
    const r = f.r * 1.7;
    ctx.globalAlpha = alpha;
    ctx.drawImage(dot, f.x - r, f.y - r, r * 2, r * 2);
  }
  ctx.globalAlpha = 1;
};

const drawingScale = () => (width <= PHONE ? PHONE_SCALE : 1);

const drawSky = (ctx: Ctx) => {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, width, height);

  ctx.fillStyle = COLOURS.star;
  for (const s of stars) {
    ctx.globalAlpha =
      (0.35 + 0.65 * (0.5 + 0.5 * Math.sin(time * s.speed + s.phase))) *
      (s.r / 1.3) *
      (1 - s.y);
    ctx.beginPath();
    ctx.arc(s.x * width, s.y * height, s.r, 0, TAU);
    ctx.fill();
  }
  const breath = 0.5 + 0.5 * Math.sin(time * 0.9);
  const r = (width <= PHONE ? 78 : 130) * (0.9 + breath * 0.22);
  ctx.globalAlpha = 0.42 * (0.35 + breath * 0.65);
  ctx.drawImage(glow, star.x - r, star.y - r, r * 2, r * 2);

  ctx.save();
  const scale = drawingScale();
  ctx.translate(width, height);
  ctx.scale(scale, scale);
  ctx.translate(-SCENE_WIDTH, -SCENE_HEIGHT);
  WINDOWS.forEach(({ x, y }, i) => {
    ctx.globalAlpha =
      0.6 *
      (0.75 + 0.25 * Math.sin(time * 1.7 + i * 2) * Math.sin(time * 0.6 + i));
    ctx.drawImage(glow, x - 24, y - 24, 48, 48);
  });
  for (const p of puffs) {
    const size = (3 + p.age * 15) * p.size;
    ctx.globalAlpha =
      Math.sin(Math.min(1, p.age * 1.15 + 0.06) * Math.PI) * 0.16;
    ctx.drawImage(puff, p.x - size, p.y - size, size * 2, size * 2);
  }
  ctx.restore();
  drawFlakes(ctx);
};

const drawChildren = (ctx: Ctx) => {
  const scale = drawingScale() * ratio;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
  ctx.setTransform(scale, 0, 0, scale, -HILL.x * scale, -HILL.y * scale);
  const children = SLEDS.map((sled, i) => ({
    sled,
    i,
    at: sledderAt(i, time),
  }));
  // Those on the ridge are behind those on the face of the hill
  for (const climbing of [true, false]) {
    for (const { sled, i, at } of children) {
      if (at.climbing !== climbing) continue;
      ctx.save();
      ctx.translate(at.x, at.y);
      ctx.rotate(at.angle);
      ctx.scale(at.facing * 1.26, 1.26);
      if (climbing) drawClimb(ctx, sled[0], time + i);
      else {
        for (let k = 0; at.speed > 0.25 && k < 5; k++) {
          const z = (time * 3 + k * 0.2 + i) % 1;
          const size = 3 + z * 2.5;
          ctx.globalAlpha = (1 - z) * 0.7 * at.speed;
          ctx.drawImage(
            dot,
            -14 - z * 20 - size,
            -2 - z * 9 * ((k % 2) + 0.5) - size,
            size * 2,
            size * 2,
          );
        }
        ctx.globalAlpha = 1;
        drawRide(ctx, sled, time, at.speed, COLOURS.sledShadow);
      }
      ctx.restore();
    }
  }
};

const draw = () => {
  if (!width || !sky || !hill) return;
  drawSky(sky);
  drawChildren(hill);
};

const step = (dt: number) => {
  if (!width || !sky || !hill) return;
  time += dt;
  sinceSky += dt;
  drawChildren(hill);
  if (++frames % SKY_EVERY) return;
  moveSky(sinceSky);
  sinceSky = 0;
  drawSky(sky);
};

let frame = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let last = 0;
const show = (now: number) => {
  // Not requestAnimationFrame alone: that wakes the worker at every frame of the screen, 60 or 120 a second
  timer = setTimeout(
    () => {
      frame = requestAnimationFrame(show);
    },
    // Half a screen frame early, to be in time for the one that is due
    FRAME_MS - 8,
  );
  step(last ? Math.min(0.1, (now - last) / 1000) : 0);
  last = now;
};
const run = (on: boolean) => {
  clearTimeout(timer);
  cancelAnimationFrame(frame);
  last = 0;
  if (on) frame = requestAnimationFrame(show);
};

self.onmessage = ({ data }: MessageEvent<ToWorker>) => {
  switch (data.type) {
    case "start":
      sky = data.sky.getContext("2d");
      hill = data.hill.getContext("2d");
      break;
    case "places":
      star = data.star;
      quiet = data.quiet;
      if (
        sky &&
        hill &&
        (data.width !== width || data.height !== height || data.ratio !== ratio)
      ) {
        ({ width, height, ratio } = data);
        sky.canvas.width = Math.round(width);
        sky.canvas.height = Math.round(height);
        const scale = drawingScale() * ratio;
        hill.canvas.width = Math.round((SCENE_WIDTH - HILL.x) * scale);
        hill.canvas.height = Math.round((SCENE_HEIGHT - HILL.y) * scale);
        const count = flakeCount(width, height);
        while (flakes.length < count)
          flakes.push(newFlake(width, height, false));
        flakes.length = count;
      }
      draw();
      break;
    case "run":
      run(data.on);
      break;
  }
};
