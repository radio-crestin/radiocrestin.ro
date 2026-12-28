// The winter header's moving part, on the page's side: says where the text and the star are, and when to stop. The
// drawing itself is in scene.worker.ts. Loaded only in winter, after the page is interactive (index.tsx).
//
// No style or attribute changes while it runs: PostHog's recorder would send every one of them.

import styles from "./styles.module.scss";

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export type ToWorker =
  | { type: "start"; sky: OffscreenCanvas; hill: OffscreenCanvas }
  | { type: "run"; on: boolean }
  | {
      type: "places";
      width: number;
      height: number;
      ratio: number;
      star: { x: number; y: number };
      quiet: Box[];
    };

export interface Scene {
  /** Paused, it stands still as it is, and costs nothing */
  pause: (paused: boolean) => void;
  stop: () => void;
}

/**
 * Starts the scene in `head`, drawing inside `scene`; `star` is where the star stands. Null in a browser that can't
 * (Safari before 16.4), which keeps the still drawing.
 */
export function startScene(
  head: HTMLElement,
  scene: HTMLElement,
  star: HTMLElement,
  paused: boolean,
): Scene | null {
  if (
    !("OffscreenCanvas" in window) ||
    !HTMLCanvasElement.prototype.transferControlToOffscreen
  )
    return null;

  const worker = new Worker(new URL("./scene.worker.ts", import.meta.url), {
    type: "module",
  });
  const send = (message: ToWorker, transfer: Transferable[] = []) =>
    worker.postMessage(message, transfer);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let inView = false;
  let sent = "";

  // A canvas can be handed to a worker only once, so each start makes its own
  const canvases = [styles.sky, styles.hill].map((name) => {
    const canvas = document.createElement("canvas");
    canvas.className = name;
    scene.append(canvas);
    return canvas;
  });
  const [sky, hill] = canvases.map((c) => c.transferControlToOffscreen());
  send({ type: "start", sky, hill }, [sky, hill]);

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
    const { x, y } = box(star);
    const places: ToWorker = {
      type: "places",
      width,
      height,
      ratio: Math.min(devicePixelRatio || 1, 2),
      star: { x, y },
      quiet: [...head.querySelectorAll("[data-snow-quiet]")].map(box),
    };
    const key = JSON.stringify(places);
    if (key === sent) return;
    sent = key;
    send(places);
  };

  // Runs only while someone can see it, and is a still picture for who paused it or asked for less motion
  const update = () => {
    if (inView) measure();
    send({
      type: "run",
      on: inView && !document.hidden && !paused && !still.matches,
    });
  };

  const seen = new IntersectionObserver((entries) => {
    inView = entries[entries.length - 1].isIntersecting;
    update();
  });
  const size = new ResizeObserver(measure);

  seen.observe(head);
  size.observe(head);
  head
    .querySelectorAll("[data-snow-quiet]")
    .forEach((text) => size.observe(text));
  document.addEventListener("visibilitychange", update);
  still.addEventListener("change", update);

  return {
    pause: (now) => {
      paused = now;
      update();
    },
    stop: () => {
      seen.disconnect();
      size.disconnect();
      document.removeEventListener("visibilitychange", update);
      still.removeEventListener("change", update);
      worker.terminate();
      canvases.forEach((c) => c.remove());
    },
  };
}
