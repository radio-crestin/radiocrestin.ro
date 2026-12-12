import React, { memo, useEffect, useState } from "react";
import { toast } from "react-toastify";
import styles from "./styles.module.scss";
import Star from "@/icons/Star";
import { getStationReviews } from "@/services/getStations";
import type { IReview } from "@/models/Station";
import { formatReviewDate } from "@/utils";
import StationReply from "@/components/Reviews/StationReply";
import { CONTACT_PATHS, STATION_REPORT_LINK } from "@/components/Contact/copy";

// Memoized on the reviews array (only replaced by a fetch): the section
// re-renders with every station switch and 10s metadata poll, and
// reconciling hundreds of rows (5 stars each) on each one is wasted work.
const ReviewsList = memo(function ReviewsList({
  reviews,
  stationTitle,
}: {
  reviews: IReview[];
  stationTitle: string;
}) {
  return (
    <div className={styles.reviews_list}>
      {reviews.map((review) => (
        <div key={review.id} className={styles.review_item}>
          <div className={styles.review_header}>
            <div className={styles.review_stars}>
              {[1, 2, 3, 4, 5].map((i) => (
                <Star key={i} fillWidth={i <= review.stars ? 1 : 0} height={16} />
              ))}
            </div>
            <time className={styles.review_date} dateTime={review.created_at}>
              {formatReviewDate(review.created_at)}
            </time>
          </div>
          {review.message && (
            <p className={styles.review_message}>{review.message}</p>
          )}
          <StationReply review={review} stationTitle={stationTitle} />
        </div>
      ))}
    </div>
  );
});

interface StationReviewsSectionProps {
  stationId: number;
  stationTitle: string;
  stationSlug: string;
  // Build-time reviews, server-rendered into the static HTML so crawlers see
  // review text without JS. Must seed the first client render unchanged —
  // hydration re-rendering different content is the CLS trap.
  initialReviews?: IReview[];
}

const StationReviewsSection: React.FC<StationReviewsSectionProps> = ({
  stationId,
  stationTitle,
  stationSlug,
  initialReviews = [],
}) => {
  const [reviews, setReviews] = useState<IReview[]>(initialReviews);
  const [isLoading, setIsLoading] = useState(initialReviews.length === 0);

  // Refresh on mount (build-time data goes stale between deploys) and refetch
  // after a client-side station switch.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const fetched = await getStationReviews(stationId);
      if (cancelled) return;
      // getStationReviews returns [] for "no reviews" and "fetch failed" alike —
      // fall back to the build-time list rather than blanking visible content.
      setReviews(fetched.length > 0 ? fetched : initialReviews);
      setIsLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [stationId]);

  // Smooth-scroll to section when URL hash is #reviews (works after async load)
  useEffect(() => {
    if (isLoading) return;
    if (typeof window === "undefined") return;
    if (window.location.hash !== "#reviews") return;
    const el = document.getElementById("reviews");
    if (!el) return;
    requestAnimationFrame(() => {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }, [isLoading]);

  const handleOpenAddReview = () => {
    window.dispatchEvent(new CustomEvent("open-review-modal"));
  };

  const handleShareReviews = async () => {
    const reviewsUrl = `${window.location.origin}/${stationSlug}/#reviews`;
    try {
      await navigator.clipboard.writeText(reviewsUrl);
    } catch {
      const textArea = document.createElement("textarea");
      textArea.value = reviewsUrl;
      textArea.style.position = "fixed";
      textArea.style.opacity = "0";
      document.body.appendChild(textArea);
      textArea.select();
      document.execCommand("copy");
      document.body.removeChild(textArea);
    }
    toast.success("Link copiat");
  };

  // No client-side Review JSON-LD: the station page server-renders the
  // RadioStation node with per-review markup (author falls back to "Anonim",
  // which Google requires) — a client-side copy would duplicate that node.

  const header = (
    <div className={styles.section_header}>
      <h2 className={styles.section_title}>Recenzii pentru {stationTitle}</h2>
      <div className={styles.section_actions}>
        <button
          type="button"
          className={styles.share_button}
          onClick={handleShareReviews}
          aria-label="Copiază linkul către recenzii"
          title="Copiază linkul către recenzii"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="16" height="16">
            <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
            <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
          </svg>
          Distribuie
        </button>
        <button
          type="button"
          className={styles.add_review_button}
          onClick={handleOpenAddReview}
        >
          Adaugă o recenzie
        </button>
      </div>
    </div>
  );

  // A quiet way to tell us a station is broken, opened on this station.
  const reportLink = (
    <p className={styles.report_link}>
      {STATION_REPORT_LINK.prefix}{" "}
      <a href={`${CONTACT_PATHS.report}?station=${encodeURIComponent(stationSlug)}`}>{STATION_REPORT_LINK.link}</a>
    </p>
  );

  return (
    <section id="reviews" className={styles.reviews_section}>
      {header}
      {isLoading ? (
        <p className={styles.loading}>Se încarcă recenziile…</p>
      ) : (
        reviews.length > 0 && <ReviewsList reviews={reviews} stationTitle={stationTitle} />
      )}
      {reportLink}
    </section>
  );
};

export default StationReviewsSection;
