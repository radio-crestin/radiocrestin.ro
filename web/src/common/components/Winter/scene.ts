// The winter header's moving part, on the page's side: says where the buttons, the text and the star are, what was
// touched, and when to stop. The drawing itself is in scene.worker.ts. Loaded only in winter, after the page is
// interactive (index.tsx).
//
// No style or attribute changes while it runs: PostHog's recorder would send every one of them.

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

type Theme = "dark" | "light";

export type ToWorker =
  | { type: "start"; canvas: OffscreenCanvas; theme: Theme; still: boolean }
  | { type: "theme"; theme: Theme }
  | { type: "run"; on: boolean; still: boolean }
  | {
      type: "places";
      width: number;
      height: number;
      ratio: number;
      star: { x: number; y: number };
      quiet: Box[];
      boxes: [number, Box][];
    }
  | {
      type: "ledge";
      id: number;
      canvas: OffscreenCanvas;
      ratio: number;
      width: number;
      height: number;
      radius: number;
      box: Box;
      side: number;
      top: number;
    }
  | { type: "drop"; id: number }
  | { type: "touch"; id: number };

const MEASURE_MS = 1000;
const TOUCH_MS = 1500;
// The room a button's snow has around it (styles.module.scss, .ledge)
const LEDGE_MARGIN = { side: 14, top: 20 };

interface Perch {
  id: number;
  width: number;
  release: () => void;
}

/** Starts the scene in `head`, drawing inside `scene`; `star` is where the star stands. Returns what stops it. */
export function startScene(
  head: HTMLElement,
  scene: HTMLElement,
  star: HTMLElement,
): () => void {
  // Older browsers (Safari before 16.4) keep the still drawing
  if (
    !("OffscreenCanvas" in window) ||
    !HTMLCanvasElement.prototype.transferControlToOffscreen
  )
    return () => {};

  const worker = new Worker(new URL("./scene.worker.ts", import.meta.url), {
    type: "module",
  });
  const send = (message: ToWorker, transfer: Transferable[] = []) =>
    worker.postMessage(message, transfer);
  const themeNow = (): Theme =>
    document.documentElement.dataset.theme === "light" ? "light" : "dark";
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const perches = new Map<HTMLElement, Perch>();
  let inView = false;
  let nextId = 1;
  let sent = "";

  // A canvas can be handed to a worker only once, so each start makes its own
  const canvas = document.createElement("canvas");
  scene.append(canvas);
  const offscreen = canvas.transferControlToOffscreen();
  send(
    {
      type: "start",
      canvas: offscreen,
      theme: themeNow(),
      still: still.matches,
    },
    [offscreen],
  );

  const perch = (slot: HTMLElement, button: HTMLElement, box: Box) => {
    const { offsetWidth: width, offsetHeight: height } = button;
    const id = nextId++;
    const el = document.createElement("canvas");
    slot.append(el);
    const own = el.transferControlToOffscreen();
    let touched = -Infinity;
    const touch = () => {
      if (performance.now() - touched < TOUCH_MS) return;
      touched = performance.now();
      send({ type: "touch", id });
    };
    button.addEventListener("pointerenter", touch, { passive: true });
    button.addEventListener("pointerdown", touch, { passive: true });
    const radius = Math.min(
      height / 2,
      parseFloat(getComputedStyle(button).borderTopLeftRadius) || 0,
    );
    const ratio = Math.min(devicePixelRatio || 1, 2);
    send(
      {
        type: "ledge",
        id,
        canvas: own,
        ratio,
        width,
        height,
        radius,
        box,
        ...LEDGE_MARGIN,
      },
      [own],
    );
    perches.set(slot, {
      id,
      width,
      release: () => {
        button.removeEventListener("pointerenter", touch);
        button.removeEventListener("pointerdown", touch);
        el.remove();
        perches.delete(slot);
        send({ type: "drop", id });
      },
    });
  };

  const measure = () => {
    const origin = scene.getBoundingClientRect();
    const { width, height } = origin;
    if (!width || !height) return;
    const box = (el: Element): Box => {
      const r = el.getBoundingClientRect();
      return {
        x: r.left - origin.left,
        y: r.top - origin.top,
        w: r.width,
        h: r.height,
      };
    };
    for (const [slot, p] of perches) if (!head.contains(slot)) p.release();
    const boxes: [number, Box][] = [];
    for (const slot of head.querySelectorAll<HTMLElement>(
      "[data-snow-ledge]",
    )) {
      const button = slot.parentElement as HTMLElement;
      const b = box(button);
      // offsetWidth, not the box: that shrinks a little while the button is pressed
      const known = perches.get(slot);
      if (b.w && known?.width !== button.offsetWidth) {
        known?.release();
        perch(slot, button, b);
      }
      const now = perches.get(slot);
      if (now) boxes.push([now.id, b]);
    }
    // Sharp enough for the children, without filling a 4K screen's worth of pixels
    const ratio = Math.min(
      devicePixelRatio || 1,
      2,
      Math.max(1, Math.sqrt(2_000_000 / (width * height))),
    );
    const { x, y } = box(star);
    const quiet = [...head.querySelectorAll("[data-snow-quiet]")].map(box);
    const places: ToWorker = {
      type: "places",
      width,
      height,
      ratio,
      star: { x, y },
      quiet,
      boxes,
    };
    const key = JSON.stringify(places);
    if (key === sent) return;
    sent = key;
    send(places);
  };

  // Runs only while someone can see it, and is a still picture for who asked for less motion
  let timer: ReturnType<typeof setInterval> | undefined;
  const update = () => {
    const on = inView && !document.hidden;
    clearInterval(timer);
    if (on) {
      measure();
      timer = setInterval(measure, MEASURE_MS);
    }
    send({ type: "run", on, still: still.matches });
  };

  const seen = new IntersectionObserver((entries) => {
    inView = entries[entries.length - 1].isIntersecting;
    update();
  });
  const theme = new MutationObserver(() =>
    send({ type: "theme", theme: themeNow() }),
  );
  const size = new ResizeObserver(measure);

  seen.observe(head);
  size.observe(head);
  theme.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  document.addEventListener("visibilitychange", update);
  still.addEventListener("change", update);

  return () => {
    clearInterval(timer);
    seen.disconnect();
    size.disconnect();
    theme.disconnect();
    document.removeEventListener("visibilitychange", update);
    still.removeEventListener("change", update);
    perches.forEach((p) => p.release());
    worker.terminate();
    canvas.remove();
  };
}
