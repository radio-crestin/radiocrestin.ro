import React from "react";
import type { IReview } from "@/models/Station";
import { formatReviewDate } from "@/utils";
import { REVIEW_COPY } from "@/components/Reviews/copy";
import styles from "./styles.module.scss";

interface StationReplyProps {
  review: Pick<IReview, "station_reply" | "station_reply_at">;
  /** Named after the heading where the list has room for it. */
  stationTitle?: string;
}

/** The station's public reply under a review; nothing when it has none (or staff hid it). */
const StationReply: React.FC<StationReplyProps> = ({ review, stationTitle }) => {
  const text = review.station_reply?.trim();
  if (!text) return null;
  const heading = stationTitle ? `${REVIEW_COPY.replyHeading} ${stationTitle}` : REVIEW_COPY.replyHeading;
  return (
    <div className={styles.reply}>
      <p className={styles.heading}>
        <span className={styles.author}>{heading}</span>
        {review.station_reply_at && (
          <time className={styles.date} dateTime={review.station_reply_at}>
            {formatReviewDate(review.station_reply_at)}
          </time>
        )}
      </p>
      <p className={styles.text}>{text}</p>
    </div>
  );
};

export default StationReply;
