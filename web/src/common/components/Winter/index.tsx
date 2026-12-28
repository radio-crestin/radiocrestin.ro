import { useEffect, useRef } from "react";

import styles from "./styles.module.scss";

/**
 * The winter header (December to February): a hill at dusk with children on sleds, under a star like the one of
 * Bethlehem. The drawing is CSS, there at first paint; what moves comes after (scene.ts). The rest of the year it is
 * an empty element that loads nothing. Goes first in a header, whose content stands above it.
 */
export const WinterScene = ({ page }: { page: "home" | "station" }) => {
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const star = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const head = root.current?.parentElement;
    if (document.documentElement.dataset.season !== "winter" || !head) return;
    let stop: (() => void) | null = null;
    let gone = false;
    import("./scene")
      .then(({ startScene }) => {
        if (!gone && canvas.current && star.current)
          stop = startScene(head, canvas.current, star.current);
      })
      // Offline or a new deploy: the still drawing stays
      .catch(() => {});
    return () => {
      gone = true;
      stop?.();
    };
  }, []);

  return (
    <div
      ref={root}
      className={`${styles.scene} ${styles[page]}`}
      aria-hidden="true"
    >
      <span ref={star} className={styles.star} />
      <canvas ref={canvas} />
    </div>
  );
};

/** Inside a button or a card (position: relative): the snow that builds up on its top edge in winter */
export const SnowLedge = () => (
  <canvas className={styles.ledge} data-snow-ledge="" aria-hidden="true" />
);
