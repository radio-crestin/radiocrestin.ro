// Opens a station's stream address in the browser: to check it, only until it could play (no sound, and no
// autoplay, which browsers refuse without a click); from the play button, out loud. HLS (.m3u8) goes through
// hls.js where the browser has no HLS of its own (the player's library).

const READY_TIMEOUT_MS = 10_000;

export type StreamResult = "ok" | "failed" | "insecure";

export interface StreamTest {
  /** "ok" once it could play (a check) or plays (out loud); "failed" on an error or after 10 s; "insecure" for
   * http:// on this https page. */
  ready: Promise<StreamResult>;
  stop: () => void;
}

export function isHlsUrl(url: string): boolean {
  try {
    return new URL(url).pathname.toLowerCase().endsWith(".m3u8");
  } catch {
    return false;
  }
}

/** An http:// stream that the browser won't play on this https:// page (it tries https:// first). */
export function isBlockedHere(url: string, pageProtocol: string): boolean {
  return pageProtocol === "https:" && url.toLowerCase().startsWith("http://");
}

export function openStream(url: string, { audible }: { audible: boolean }): StreamTest {
  const audio = new Audio();
  audio.muted = !audible;
  audio.preload = "auto";
  let destroyHls: (() => void) | null = null;
  let stopped = false;
  let finish: (result: StreamResult) => void = () => {};

  const ready = new Promise<StreamResult>((resolve) => {
    const timer = window.setTimeout(() => finish("failed"), READY_TIMEOUT_MS);
    finish = (result) => {
      window.clearTimeout(timer);
      const blocked = result === "failed" && isBlockedHere(url, window.location.protocol);
      resolve(blocked ? "insecure" : result);
    };
  });
  audio.addEventListener(audible ? "playing" : "canplay", () => finish("ok"), { once: true });
  audio.addEventListener("error", () => finish("failed"), { once: true });

  async function start() {
    if (isHlsUrl(url) && !audio.canPlayType("application/vnd.apple.mpegurl")) {
      const Hls = (await import("hls.js")).default;
      if (stopped) return;
      if (!Hls.isSupported()) return finish("failed");
      const hls = new Hls({ enableWorker: true });
      destroyHls = () => hls.destroy();
      hls.on(Hls.Events.ERROR, (_event, data) => data.fatal && finish("failed"));
      hls.loadSource(url);
      hls.attachMedia(audio);
    } else {
      audio.src = url;
      audio.load();
    }
    // A failed load rejects play(): the "error" event or the timeout decides.
    if (audible) audio.play().catch(() => {});
  }
  start();

  return {
    ready,
    stop() {
      stopped = true;
      audio.pause();
      destroyHls?.();
      audio.removeAttribute("src");
      audio.load();
    },
  };
}
