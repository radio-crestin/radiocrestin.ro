import React, { memo, useEffect, useRef, useState } from "react";
import { toast } from "react-toastify";
import styles from "./styles.module.scss";
import { getStationReviews } from "@/services/getStations";
import type { IReview } from "@/models/Station";
import { formatReviewDate } from "@/utils";
import Rating from "@/components/Rating";
import MoreReviews from "@/components/Reviews/MoreReviews";
import StationReply from "@/components/Reviews/StationReply";
import {
  firstPage,
  hasMore,
  isIncomplete,
  isWaiting,
  placeholdersOf,
  withAnswer,
  withMore,
  withoutAnswer,
  type InitialReviews,
} from "@/components/Reviews/reviewPages";
import { CONTACT_PATHS, STATION_REPORT_LINK } from "@/components/Contact/copy";

// Memoized: the section re-renders with every station switch and 10s metadata
// poll, and a click on "more" only has the new ones to render.
const Review = memo(function Review({
  review,
  stationTitle,
}: {
  review: IReview;
  stationTitle: string;
}) {
  return (
    <div className={styles.review_item}>
      <div className={styles.review_header}>
        <Rating stars={review.stars} className={styles.review_stars} />
        <time className={styles.review_date} dateTime={review.created_at}>
          {formatReviewDate(review.created_at)}
        </time>
      </div>
      {review.message && (
        <p className={styles.review_message}>{review.message}</p>
      )}
      <StationReply review={review} stationTitle={stationTitle} />
    </div>
  );
});

interface StationReviewsSectionProps {
  stationId: number;
  stationTitle: string;
  stationSlug: string;
  // The build's first page of reviews, server-rendered into the static HTML so
  // crawlers see review text without JS; the total puts the "more" button there
  // too. Must seed the first client render unchanged — hydration re-rendering
  // different content is the CLS trap.
  initialReviews?: InitialReviews;
}

const NO_REVIEWS: InitialReviews = { reviews: [], total: 0 };

const StationReviewsSection: React.FC<StationReviewsSectionProps> = ({
  stationId,
  stationTitle,
  stationSlug,
  initialReviews = NO_REVIEWS,
}) => {
  const station = { stationId, stationTitle };
  const [pages, setPages] = useState(() => firstPage(station, initialReviews));
  const pagesRef = useRef(pages);
  pagesRef.current = pages;
  const [isLoading, setIsLoading] = useState(initialReviews.total === 0);
  const listRef = useRef<HTMLDivElement>(null);
  /** The request on its way; an answer to any other one is ignored. */
  const requestRef = useRef<Promise<IReview[]> | null>(null);

  const fetchReviews = async () => {
    const request = getStationReviews(stationId);
    requestRef.current = request;
    const reviews = await request;
    if (requestRef.current !== request) return;
    requestRef.current = null;
    if (reviews.length > 0) {
      const answer = firstPage(station, { reviews, total: reviews.length });
      setPages((current) => withAnswer(current, answer));
    } else {
      // getStationReviews returns [] for "no reviews" and "fetch failed" alike —
      // fall back to the build-time list rather than blanking visible content.
      // After a switch, a click on the last station's button is not this one's.
      if (pagesRef.current.stationId === stationId && isWaiting(pagesRef.current)) {
        toast.error("Nu am putut încărca recenziile. Încearcă din nou.");
      }
      setPages((current) => withoutAnswer(current, firstPage(station, initialReviews)));
    }
    setIsLoading(false);
  };

  // Refresh on mount (build-time data goes stale between deploys) and refetch
  // after a client-side station switch.
  useEffect(() => {
    fetchReviews();
    return () => {
      requestRef.current = null;
    };
  }, [stationId]);

  const shownReviews = pages.reviews.slice(0, pages.wanted);

  const handleShowMore = () => {
    setPages(withMore);
    // The refresh failed: ask again.
    if (isIncomplete(pages) && !requestRef.current) fetchReviews();
  };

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
          aria-label="Distribuie: copiază linkul către recenzii"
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
        shownReviews.length > 0 && (
          <div ref={listRef} className={styles.reviews_list}>
            {shownReviews.map((review) => (
              <Review key={review.id} review={review} stationTitle={pages.stationTitle} />
            ))}
            {/* The list grows with the click, so a slow answer doesn't push the page down later */}
            {Array.from({ length: placeholdersOf(pages) }, (_, i) => (
              <div key={`placeholder-${i}`} className={styles.review_item} aria-hidden="true">
                <div className={styles.review_header}>
                  <span className={styles.placeholder_stars} />
                  <span className={styles.review_date}>&nbsp;</span>
                </div>
              </div>
            ))}
          </div>
        )
      )}
      {hasMore(pages) && (
        <MoreReviews
          listRef={listRef}
          shown={shownReviews.length}
          // After a station switch the last station's reviews stay until the answer
          isLoading={isWaiting(pages) || pages.stationId !== stationId}
          onClick={handleShowMore}
        />
      )}
      {reportLink}
    </section>
  );
};

export default StationReviewsSection;
