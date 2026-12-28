// The children on the hill, drawn with their feet (or the sled's runners) at 0,0, looking to the right.

type Ctx = OffscreenCanvasRenderingContext2D;

const TAU = Math.PI * 2;
const SKIN = "#e9b98e";
const FUR = "#f6e7cb";
const BOOT = "#4a2c20";
const TROUSERS = "#6b4a35";
const TROUSERS_FAR = "#573a2a";
const WOOD = "#a9713f";
const RUNNER = "#5d3a26";

export interface Child {
  coat: string;
  hat: string;
  scarf: string;
}

/** The children of each sled, the one in front first */
export const SLEDS: Child[][] = [
  [{ coat: "#8e3b2e", hat: "#6f7341", scarf: "#d9a34e" }],
  [
    { coat: "#6f7341", hat: "#b5654a", scarf: "#8e3b2e" },
    { coat: "#c98a3c", hat: "#7a4a4f", scarf: "#6f7341" },
  ],
  [{ coat: "#4c6a60", hat: "#c98a3c", scarf: "#b5654a" }],
  [
    { coat: "#7a4a4f", hat: "#c98a3c", scarf: "#d9a34e" },
    { coat: "#b5654a", hat: "#4c6a60", scarf: "#7a4a4f" },
  ],
];

const line = (
  ctx: Ctx,
  colour: string,
  width: number,
  path: (ctx: Ctx) => void,
) => {
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.beginPath();
  path(ctx);
  ctx.stroke();
};

const disc = (ctx: Ctx, x: number, y: number, r: number, colour: string) => {
  ctx.fillStyle = colour;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, TAU);
  ctx.fill();
};

function head(ctx: Ctx, x: number, y: number, child: Child, time: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(0.95, 0.95);
  const wave = Math.sin(time * 5 + x) * 1.3;
  line(ctx, child.scarf, 2.3, (c) => {
    c.moveTo(-1.6, 3.4);
    c.quadraticCurveTo(-6, 3.6 + wave * 0.5, -10, 2.4 + wave);
  });
  disc(ctx, 0.3, 0, 3.7, SKIN);
  disc(ctx, 2.4, 1.1, 0.75, "#d6875f");
  disc(ctx, 2.1, -0.5, 0.5, "#3a2119");
  ctx.fillStyle = child.hat;
  ctx.beginPath();
  ctx.moveTo(-3.9, -0.5);
  ctx.bezierCurveTo(-4.3, -4.6, -1.4, -5.6, 0.4, -5.5);
  ctx.bezierCurveTo(3, -5.4, 4.5, -3.6, 4.3, -1.2);
  ctx.closePath();
  ctx.fill();
  line(ctx, FUR, 1.7, (c) => {
    c.moveTo(-3.7, -0.7);
    c.lineTo(4.1, -1.3);
  });
  disc(ctx, -0.7, -6.1, 1.45, FUR);
  line(ctx, child.scarf, 2.4, (c) => {
    c.moveTo(-2.8, 3.5);
    c.quadraticCurveTo(0.2, 4.8, 3, 3.4);
  });
  ctx.restore();
}

function sled(ctx: Ctx) {
  line(ctx, RUNNER, 1.6, (c) => {
    c.moveTo(-12, -1);
    c.lineTo(8, -1);
    c.bezierCurveTo(12.6, -1, 14.6, -4.6, 11.4, -7);
    c.moveTo(-7, -5);
    c.lineTo(-7, -1.4);
    c.moveTo(5, -5);
    c.lineTo(5, -1.4);
  });
  line(ctx, WOOD, 2.5, (c) => {
    c.moveTo(-12, -5.4);
    c.lineTo(10, -5.4);
  });
}

function seated(
  ctx: Ctx,
  x: number,
  child: Child,
  time: number,
  lean: number,
  armsUp: boolean,
) {
  ctx.save();
  ctx.translate(x, -6.4);
  line(ctx, TROUSERS, 3.7, (c) => {
    c.moveTo(0, -1.4);
    c.quadraticCurveTo(5, -4.4, 9.2, -0.8);
  });
  disc(ctx, 10, -1.4, 2, BOOT);
  ctx.rotate(lean);
  ctx.fillStyle = child.coat;
  ctx.beginPath();
  ctx.moveTo(-4.4, 0.6);
  ctx.bezierCurveTo(-5.4, -7, -3.4, -11.4, 0, -11.6);
  ctx.bezierCurveTo(3.4, -11.4, 4.6, -7, 4, 0.6);
  ctx.closePath();
  ctx.fill();
  line(ctx, child.coat, 2.7, (c) => {
    c.moveTo(0.6, -8);
    if (armsUp) c.quadraticCurveTo(4, -12, 7, -15 - Math.sin(time * 4) * 1.5);
    else c.quadraticCurveTo(5, -6, 8, -5.2);
  });
  head(ctx, 0.4, -14.6, child, time * 1.6);
  ctx.restore();
}

/** One or two children on their sled; speed 0-1 leans them back */
export function drawRide(
  ctx: Ctx,
  children: Child[],
  time: number,
  speed: number,
  shadow: string,
) {
  ctx.lineCap = ctx.lineJoin = "round";
  ctx.fillStyle = shadow;
  ctx.beginPath();
  ctx.ellipse(1, 1, 15, 2, 0, 0, TAU);
  ctx.fill();
  sled(ctx);
  const lean = -0.16 - speed * 0.1;
  const [front, back] = children;
  if (back) seated(ctx, -7.6, back, time, lean, false);
  // Alone on the sled, a child holds the arms up on the way down
  seated(ctx, back ? 1 : -3, front, time, lean, !back && speed > 0.25);
}

/** A child walking back up with the sled on a rope */
export function drawClimb(ctx: Ctx, child: Child, time: number) {
  ctx.lineCap = ctx.lineJoin = "round";
  const step = time * 5.2;
  const bob = Math.abs(Math.sin(step)) * 0.7;
  ctx.save();
  ctx.translate(-21, 0);
  ctx.scale(0.9, 0.9);
  sled(ctx);
  ctx.restore();
  line(ctx, RUNNER, 0.8, (c) => {
    c.moveTo(-10.5, -5.4);
    c.quadraticCurveTo(-6, -8, -4, -10 - bob);
  });
  ctx.save();
  ctx.translate(0, -bob);
  for (const [phase, colour] of [
    [step + Math.PI, TROUSERS_FAR],
    [step, TROUSERS],
  ] as const) {
    const a = Math.sin(phase) * 0.5;
    line(ctx, colour, 3.4, (c) => {
      c.moveTo(0, -9);
      c.lineTo(Math.sin(a) * 8, -9 + Math.cos(a) * 8);
    });
    disc(ctx, Math.sin(a) * 8.6 + 0.6, -9 + Math.cos(a) * 8.1, 1.8, BOOT);
  }
  ctx.rotate(0.1);
  ctx.fillStyle = child.coat;
  ctx.beginPath();
  ctx.moveTo(-4.6, -6.6);
  ctx.bezierCurveTo(-5.2, -14.4, -3.4, -18.6, 0, -18.8);
  ctx.bezierCurveTo(3.6, -18.6, 4.8, -14.4, 4.4, -6.6);
  ctx.closePath();
  ctx.fill();
  line(ctx, child.coat, 2.8, (c) => {
    c.moveTo(-0.6, -15.4);
    c.quadraticCurveTo(-3.4, -13, -4.4, -10);
  });
  head(ctx, 0.6, -21.8, child, time);
  ctx.restore();
}
