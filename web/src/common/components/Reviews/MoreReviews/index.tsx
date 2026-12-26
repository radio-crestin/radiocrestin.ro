import React, { useLayoutEffect, useRef } from "react";
import { roPlural } from "@/utils";
import { REVIEWS_PAGE_SIZE } from "@/components/Reviews/reviewPages";
import styles from "./styles.module.scss";

interface MoreReviewsProps {
  /** The list it adds to, right above it. */
  listRef: React.RefObject<HTMLElement | null>;
  /** How many reviews the list shows now. */
  shown: number;
  /** The reviews are on their way: clicks do nothing until they arrive. */
  isLoading?: boolean;
  onClick: () => void;
}

// The browser keeps what is in view in its place (scroll anchoring). With only the
// button in view, the new rows would land above the screen, unseen: it is off for
// the frame that adds them.
const skipScrollAnchoring = () => {
  const { style } = document.documentElement;
  style.overflowAnchor = "none";
  requestAnimationFrame(() => setTimeout(() => (style.overflowAnchor = "")));
};

/** The button under a list of reviews that shows the next ones, with the click. The page and the focus stay where they are. */
const MoreReviews: React.FC<MoreReviewsProps> = ({ listRef, shown, isLoading = false, onClick }) => {
  const buttonRef = useRef<HTMLButtonElement>(null);
  const clickedRef = useRef(false);

  // A cleanup, so that it runs when the last reviews take the button away.
  useLayoutEffect(
    () => () => {
      if (!clickedRef.current) return;
      clickedRef.current = false;
      const button = buttonRef.current;
      if (!button || document.activeElement !== button) return;
      queueMicrotask(() => {
        if (button.isConnected) return;
        // The focus went with the button: the first new review gets it
        const review = listRef.current?.children[shown] as HTMLElement | undefined;
        if (!review) return;
        review.tabIndex = -1;
        review.focus({ preventScroll: true });
      });
    },
    [listRef, shown],
  );

  return (
    <div className={styles.more}>
      <button
        ref={buttonRef}
        type="button"
        className={styles.more_button}
        // Not `disabled`, which would drop the focus
        aria-disabled={isLoading || undefined}
        onClick={() => {
          if (isLoading) return;
          clickedRef.current = true;
          skipScrollAnchoring();
          onClick();
        }}
      >
        {isLoading ? "Se încarcă…" : "Vezi mai multe recenzii"}
      </button>
      {/* For screen readers: the new reviews come before the button, which keeps the focus */}
      <span role="status" className={styles.status}>
        {shown > REVIEWS_PAGE_SIZE && `Se afișează ${roPlural(shown, "recenzie", "recenzii")}`}
      </span>
    </div>
  );
};

export default MoreReviews;
