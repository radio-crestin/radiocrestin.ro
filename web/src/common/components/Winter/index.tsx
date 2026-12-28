import { useEffect, useRef, useState } from "react";

import PauseIcon from "@/icons/Pause";
import PlayIcon from "@/icons/Play";
import type { Scene } from "./scene";
import styles from "./styles.module.scss";

const PAUSED_KEY = "winter-paused";

const readPaused = () => {
  try {
    return localStorage.getItem(PAUSED_KEY) !== null;
  } catch {
    return false;
  }
};

const keepPaused = (paused: boolean) => {
  try {
    if (paused) localStorage.setItem(PAUSED_KEY, "1");
    else localStorage.removeItem(PAUSED_KEY);
  } catch {
    // Storage blocked: it holds until the page is left
  }
};

/**
 * The winter header (December to February): a hill at night with children on sleds, under a star like the one of
 * Bethlehem. The drawing is CSS, there at first paint; what moves comes after (scene.ts, drawn in a worker), with a
 * button that pauses it, on this device until it is pressed again. The rest of the year it is an empty element that
 * loads nothing. Goes first in a header, whose content stands above it.
 */
export const WinterScene = ({ page }: { page: "home" | "station" }) => {
  const root = useRef<HTMLDivElement>(null);
  const star = useRef<HTMLSpanElement>(null);
  const scene = useRef<Scene | null>(null);
  // Null until something moves: then there is nothing to pause
  const [paused, setPaused] = useState<boolean | null>(null);

  useEffect(() => {
    const head = root.current?.parentElement;
    if (document.documentElement.dataset.season !== "winter" || !head) return;
    let gone = false;
    import("./scene")
      .then(({ startScene }) => {
        if (gone || !root.current || !star.current) return;
        const asPaused = readPaused();
        scene.current = startScene(head, root.current, star.current, asPaused);
        if (scene.current) setPaused(asPaused);
      })
      // Offline or a new deploy: the still drawing stays
      .catch(() => {});
    return () => {
      gone = true;
      scene.current?.stop();
      scene.current = null;
    };
  }, []);

  const toggle = () => {
    scene.current?.pause(!paused);
    keepPaused(!paused);
    setPaused(!paused);
  };
  const label = paused ? "Pornește animația" : "Oprește animația";

  return (
    <>
      <div
        ref={root}
        className={`${styles.scene} ${styles[page]}`}
        aria-hidden="true"
      >
        <span ref={star} className={styles.star} />
      </div>
      {paused !== null && (
        <button
          type="button"
          className={styles.pause}
          onClick={toggle}
          aria-label={label}
          title={label}
          data-winter-paused={paused || undefined}
        >
          {paused ? <PlayIcon size={16} /> : <PauseIcon size={16} />}
        </button>
      )}
    </>
  );
};
