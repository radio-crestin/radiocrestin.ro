import React from "react";
import styles from "./styles.module.scss";

interface RatingProps {
  /** Out of 5; a review has whole stars. */
  stars: number;
  /** Sets the size of a star and the space between two: --star-size, --star-gap. */
  className: string;
}

/**
 * A review's five stars as one element. Five <Star>s are ten, and a review
 * list repeats them on every row.
 */
const Rating: React.FC<RatingProps> = ({ stars, className }) => {
  const full = [1, 2, 3, 4, 5].filter((i) => i <= stars).length;
  return (
    <span
      role="img"
      aria-label={`${full} din 5 stele`}
      className={`${styles.rating} ${styles[`full_${full}`]} ${className}`}
    />
  );
};

export default Rating;
