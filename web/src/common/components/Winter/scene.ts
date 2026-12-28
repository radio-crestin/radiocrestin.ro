// Everything that moves in the winter header: falling snow, the children on the hill, the star's glow, the smoke, and
// the snow on the buttons. Loaded only in winter, after the page is interactive (WinterScene.tsx).
//
// It must cost little while someone listens for hours: one canvas of the header's size at 30 frames a second, small ones
// on the buttons that are redrawn only when their snow changed, and nothing at all out of view or in a hidden tab. No
// style or attribute changes per frame: PostHog's recorder would send every one of them.

import { drawClimb, drawRide, SLEDS } from "./figures";
import { Ledge } from "./ledge";
import { SCENE_HEIGHT, SCENE_WIDTH, sledderAt } from "./sledding";

const TAU = Math.PI * 2;
const FRAME_MS = 1000 / 30;
const PHONE = 768;
// As in styles.module.scss: the drawing's size on phones
const PHONE_SCALE = 0.66;
// Seconds between two looks at where the buttons are and between two drawings of their snow
const MEASURE_EVERY = 1;
const LEDGE_EVERY = 0.25;
const LEDGE_GROWTH = 0.22;
// The room a button's canvas has around it (styles.module.scss, .ledge)
const LEDGE_MARGIN = { side: 14, top: 20 };

// In the drawing's units, as the SVGs have them
const CHIMNEY = { x: 574, y: 281 };
const WINDOWS = [
  { x: 548, y: 305 },
  { x: 571, y: 305 },
];

const LOOKS = {
  dark: {
    flake: "255,240,217",
    alpha: 0.92,
    glow: "255,205,125",
    glowAlpha: 0.42,
    smoke: 0.2,
    window: 0.55,
    shadow: "rgba(84,44,20,.28)",
    ledge: {
      snow: ["#fffcf6", "#fcf1df", "#e2bf95"],
      shadow: "rgba(20,8,3,.5)",
    },
  },
  light: {
    flake: "255,255,255",
    alpha: 1,
    glow: "255,196,92",
    glowAlpha: 0.4,
    smoke: 0.7,
    window: 0.3,
    shadow: "rgba(150,96,44,.2)",
    ledge: {
      snow: ["#ffffff", "#fffdf8", "#ecd0a6"],
      shadow: "rgba(130,78,28,.4)",
    },
  },
} satisfies Record<
  string,
  { ledge: { snow: [string, string, string]; shadow: string } } & Record<
    string,
    unknown
  >
>;

interface Flake {
  x: number;
  y: number;
  r: number;
  fall: number;
  drift: number;
  alpha: number;
  sway: number;
  phase: number;
  near: boolean;
}

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Perch {
  canvas: HTMLCanvasElement;
  ledge: Ledge;
  box: Box;
  changed: boolean;
  touched: number;
  release: () => void;
}

const between = (a: number, b: number) => a + Math.random() * (b - a);

const softDot = (radius: number, rgb: string, stops: [number, number][]) => {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = radius * 2;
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
  return canvas;
};

// Slow swells with a gust now and then
const wind = (t: number) =>
  Math.sin(t * 0.11) * 0.5 +
  Math.sin(t * 0.047 + 2) * 0.5 +
  Math.max(0, Math.sin(t * 0.19 + 1)) ** 6 * 1.1;

/** Starts the scene in `head`, drawing on `canvas`; `star` is where the star stands. Returns what stops it. */
export function startScene(
  head: HTMLElement,
  canvas: HTMLCanvasElement,
  star: HTMLElement,
): () => void {
  const ctx = canvas.getContext("2d");
  if (!ctx) return () => {};

  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let look: (typeof LOOKS)["dark" | "light"] = LOOKS.dark;
  let dot: HTMLCanvasElement;
  let glow: HTMLCanvasElement;
  let puff: HTMLCanvasElement;
  let width = 0;
  let height = 0;
  let time = between(0, 60);
  let sinceMeasure = 0;
  let sinceLedges = 0;
  let sincePuff = 0;
  let glowAt = { x: 0, y: 0, r: 0 };
  let quiet: Box[] = [];
  const flakes: Flake[] = [];
  const perches = new Map<HTMLCanvasElement, Perch>();
  const puffs: { x: number; y: number; age: number; size: number }[] = [];
  const stars = Array.from({ length: 46 }, () => ({
    x: Math.random(),
    y: Math.random() ** 1.3 * 0.5,
    r: between(0.5, 1.3),
    speed: between(0.4, 1.4),
    phase: between(0, TAU),
  }));

  const fall = (f: Partial<Flake>, fromTop: boolean): Flake => {
    const depth = Math.random() ** 1.9;
    f.near ??= flakes.length % 5 < 2;
    f.r = f.near ? 1.2 + depth * 3.1 : 0.8 + depth * 1.6;
    f.fall = (f.near ? 14 : 9) + depth * (f.near ? 38 : 24);
    f.drift = 8 + depth * 30;
    f.alpha = 0.3 + depth * 0.6;
    f.sway = between(0.35, 0.9);
    f.phase = between(0, TAU);
    f.x = between(-60, width + 60);
    f.y = fromTop ? -20 : between(-20, height);
    return f as Flake;
  };

  const paint = () => {
    look =
      LOOKS[
        document.documentElement.dataset.theme === "light" ? "light" : "dark"
      ];
    dot = softDot(16, look.flake, [
      [0, 1],
      [0.35, 0.95],
      [0.6, 0.45],
      [1, 0],
    ]);
    glow = softDot(64, look.glow, [
      [0, 0.9],
      [0.15, 0.5],
      [0.45, 0.14],
      [1, 0],
    ]);
    puff = softDot(32, look.flake, [
      [0, 0.5],
      [0.5, 0.22],
      [1, 0],
    ]);
    perches.forEach((p) => (p.changed = true));
  };

  const measure = () => {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) return;
    if (w !== width || h !== height) {
      width = w;
      height = h;
      // Sharp enough for the children, without filling a 4K screen's worth of pixels
      const ratio = Math.min(
        devicePixelRatio || 1,
        2,
        Math.max(1, Math.sqrt(2_000_000 / (w * h))),
      );
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);
      const count = Math.round(Math.min(230, Math.max(75, (w * h) / 4000)));
      while (flakes.length < count) flakes.push(fall({}, false));
      flakes.length = count;
    }

    const origin = canvas.getBoundingClientRect();
    const box = (el: Element): Box => {
      const r = el.getBoundingClientRect();
      return {
        x: r.left - origin.left,
        y: r.top - origin.top,
        w: r.width,
        h: r.height,
      };
    };
    const s = box(star);
    glowAt = { x: s.x, y: s.y, r: w <= PHONE ? 78 : 130 };
    quiet = [...head.querySelectorAll("[data-snow-quiet]")].map(box);

    for (const [el, perch] of perches) {
      if (el.isConnected && head.contains(el)) continue;
      perch.release();
      perches.delete(el);
    }
    for (const el of head.querySelectorAll<HTMLCanvasElement>(
      "canvas[data-snow-ledge]",
    )) {
      const parent = el.parentElement as HTMLElement;
      const b = box(parent);
      const known = perches.get(el);
      if (!b.w) {
        if (known) known.box = b;
        continue;
      }
      // Layout sizes, not the box: it shrinks a little while the button is pressed
      const [pw, ph] = [parent.offsetWidth, parent.offsetHeight];
      if (known && known.ledge.width === pw) {
        known.box = b;
        continue;
      }
      known?.release();
      const radius = Math.min(
        ph / 2,
        parseFloat(getComputedStyle(parent).borderTopLeftRadius) || 0,
      );
      const perch: Perch = {
        canvas: el,
        ledge: new Ledge(pw, ph, radius, between(0, 9)),
        box: b,
        changed: true,
        touched: 0,
        release: () => {
          parent.removeEventListener("pointerenter", touch);
          parent.removeEventListener("pointerdown", touch);
        },
      };
      const touch = () => {
        if (still.matches || performance.now() - perch.touched < 1500) return;
        perch.touched = performance.now();
        perch.ledge.shake();
      };
      parent.addEventListener("pointerenter", touch, { passive: true });
      parent.addEventListener("pointerdown", touch, { passive: true });
      const ratio = Math.min(devicePixelRatio || 1, 2);
      el.width = Math.round(el.clientWidth * ratio);
      el.height = Math.round(el.clientHeight * ratio);
      if (still.matches) perch.ledge.grow(perch.ledge.max * 0.6);
      perches.set(el, perch);
    }
  };

  const drawLedge = (p: Perch) => {
    const c = p.canvas.getContext("2d");
    if (!c || !p.canvas.clientWidth) return;
    const ratio = p.canvas.width / p.canvas.clientWidth;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, p.canvas.width, p.canvas.height);
    c.setTransform(
      ratio,
      0,
      0,
      ratio,
      LEDGE_MARGIN.side * ratio,
      LEDGE_MARGIN.top * ratio,
    );
    p.ledge.draw(c, look.ledge);
    p.changed = false;
  };

  const move = (dt: number) => {
    const w = wind(time);
    for (const f of flakes) {
      const before = f.y;
      f.y += f.fall * dt;
      f.x += (w * f.drift + Math.sin(time * f.sway + f.phase) * 7) * dt;
      if (f.y > height + 20) fall(f, true);
      if (f.x < -70) f.x += width + 140;
      else if (f.x > width + 70) f.x -= width + 140;
      if (!f.near) continue;
      for (const p of perches.values()) {
        const { box, ledge } = p;
        const x = f.x - box.x;
        if (!box.w || x < 0 || x > box.w) continue;
        const top = box.y + ledge.surfaceAt(x);
        if (before <= top && f.y > top) {
          ledge.land(x, f.r);
          p.changed = true;
          fall(f, true);
          break;
        }
      }
    }
    for (const p of perches.values()) p.ledge.fall(dt);

    sincePuff += dt;
    if (sincePuff > 0.55) {
      sincePuff = 0;
      puffs.push({ ...CHIMNEY, age: 0, size: between(0.8, 1.2) });
    }
    for (let i = puffs.length; i--;) {
      const p = puffs[i];
      p.age += dt / 6;
      p.y -= dt * (14 - p.age * 6);
      p.x += dt * (4 + w * 9) * p.age * 1.6;
      if (p.age >= 1) puffs.splice(i, 1);
    }
  };

  const drawFlakes = (near: boolean) => {
    for (const f of flakes) {
      if (f.near !== near) continue;
      // Behind a button or a card it is out of sight, and behind the text it is fainter
      let hidden = false;
      for (const { box } of perches.values()) {
        if (
          f.x > box.x &&
          f.x < box.x + box.w &&
          f.y > box.y + 2 &&
          f.y < box.y + box.h
        )
          hidden = true;
      }
      if (hidden) continue;
      let alpha =
        f.alpha * look.alpha * Math.min(1, Math.max(0, (f.y + 20) / 60));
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

  const draw = () => {
    const ratio = canvas.width / width;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);

    if (look === LOOKS.dark) {
      ctx.fillStyle = "#ffe9c4";
      for (const s of stars) {
        ctx.globalAlpha =
          (0.35 + 0.65 * (0.5 + 0.5 * Math.sin(time * s.speed + s.phase))) *
          (s.r / 1.3) *
          (1 - s.y);
        ctx.beginPath();
        ctx.arc(s.x * width, s.y * height, s.r, 0, TAU);
        ctx.fill();
      }
    }
    const breath = 0.5 + 0.5 * Math.sin(time * 0.9);
    const r = glowAt.r * (0.9 + breath * 0.22);
    ctx.globalAlpha = look.glowAlpha * (0.35 + breath * 0.65);
    ctx.drawImage(glow, glowAt.x - r, glowAt.y - r, r * 2, r * 2);
    ctx.globalAlpha = 1;
    drawFlakes(false);

    ctx.save();
    const scale = width <= PHONE ? PHONE_SCALE : 1;
    ctx.translate(width, height);
    ctx.scale(scale, scale);
    ctx.translate(-SCENE_WIDTH, -SCENE_HEIGHT);
    WINDOWS.forEach(({ x, y }, i) => {
      ctx.globalAlpha =
        look.window *
        (0.75 + 0.25 * Math.sin(time * 1.7 + i * 2) * Math.sin(time * 0.6 + i));
      ctx.drawImage(glow, x - 24, y - 24, 48, 48);
    });
    for (const p of puffs) {
      const size = (3 + p.age * 15) * p.size;
      ctx.globalAlpha =
        Math.sin(Math.min(1, p.age * 1.15 + 0.06) * Math.PI) * look.smoke;
      ctx.drawImage(puff, p.x - size, p.y - size, size * 2, size * 2);
    }
    ctx.globalAlpha = 1;
    // Those on the ridge are behind those on the face of the hill
    const children = SLEDS.map((sled, i) => ({
      sled,
      i,
      at: sledderAt(i, time),
    }));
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
          drawRide(ctx, sled, time, at.speed, look.shadow);
        }
        ctx.restore();
      }
    }
    ctx.restore();
    drawFlakes(true);
  };

  const step = (dt: number) => {
    time += dt;
    sinceMeasure += dt;
    if (sinceMeasure >= MEASURE_EVERY) {
      sinceMeasure = 0;
      measure();
    }
    if (!width) return;
    move(dt);
    draw();
    sinceLedges += dt;
    const due = sinceLedges >= LEDGE_EVERY;
    for (const p of perches.values()) {
      if (due && p.box.w) {
        p.ledge.grow(LEDGE_GROWTH * sinceLedges);
        p.changed = true;
      }
      // Falling crumbs need every frame, and one more after the last of them
      const falling = p.ledge.crumbs.length > 0;
      if (falling || (due && p.changed)) drawLedge(p);
      if (falling) p.changed = true;
    }
    if (due) sinceLedges = 0;
  };

  let frame = 0;
  let last = 0;
  let inView = false;
  const loop = (now: number) => {
    frame = requestAnimationFrame(loop);
    // A little early is on time: a 60 Hz screen's frames come at 33.3 ms, give or take
    if (now - last < FRAME_MS - 4) return;
    step(Math.min(0.1, last ? (now - last) / 1000 : 0));
    last = now;
  };
  const stop = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    last = 0;
  };
  const drawStill = () => {
    measure();
    if (!width) return;
    draw();
    perches.forEach(drawLedge);
  };
  // Runs only while someone can see it, and is a still picture for who asked for less motion
  const update = () => {
    const run = inView && !document.hidden && !still.matches;
    if (run && !frame) {
      measure();
      frame = requestAnimationFrame(loop);
    } else if (!run && frame) stop();
    if (still.matches && inView) drawStill();
  };

  const seen = new IntersectionObserver(([entry]) => {
    inView = entry.isIntersecting;
    update();
  });
  const theme = new MutationObserver(() => {
    paint();
    if (still.matches) drawStill();
  });
  const size = new ResizeObserver(() => {
    if (still.matches) drawStill();
    else measure();
  });

  paint();
  seen.observe(head);
  size.observe(head);
  theme.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  document.addEventListener("visibilitychange", update);
  still.addEventListener("change", update);

  return () => {
    stop();
    seen.disconnect();
    size.disconnect();
    theme.disconnect();
    document.removeEventListener("visibilitychange", update);
    still.removeEventListener("change", update);
    perches.forEach((p) => p.release());
  };
}
