import { useState, type KeyboardEvent, type PointerEvent } from "react";

const MOVES: Record<string, (index: number, last: number) => number> = {
  ArrowLeft: (index) => index - 1,
  ArrowDown: (index) => index - 1,
  ArrowRight: (index) => index + 1,
  ArrowUp: (index) => index + 1,
  Home: () => 0,
  End: (_, last) => last,
};

/**
 * Reading one point of a chart whose points, 0 to `last`, stand at equal
 * steps from its left edge to its right one: the nearest to the mouse or the
 * finger, or the one the arrow keys moved to (from `start`). Null when none is
 * read. A finger leaves its point on screen until it touches something else.
 */
export default function useReading(last: number, start: number) {
  const [index, setIndex] = useState<number | null>(null);
  const read = (to: number) => setIndex(Math.min(last, Math.max(0, to)));

  const readAt = (event: PointerEvent<HTMLElement>) => {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    read(Math.round(((event.clientX - left) / width) * last));
  };

  return {
    index,
    handlers: {
      onPointerMove: readAt,
      onPointerDown: readAt,
      onPointerLeave: (event: PointerEvent) => event.pointerType === "mouse" && setIndex(null),
      onBlur: () => setIndex(null),
      onKeyDown: (event: KeyboardEvent) => {
        if (event.key === "Escape") return setIndex(null);
        const move = MOVES[event.key];
        if (!move) return;
        event.preventDefault();
        read(index === null ? start : move(index, last));
      },
    },
  };
}
