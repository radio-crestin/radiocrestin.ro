import type { IReview } from "@/models/Station";

/**
 * Reviews a list shows at first, and adds with each click (in the modal, as it scrolls): full rows of 3, 2 or 1.
 * Never all at once: they keep growing, and Radio Gosen's 500 were 17,000 of its
 * page's 20,000 elements, which slowed down every tap on it.
 */
export const REVIEWS_PAGE_SIZE = 24;

/** A station's reviews as the build ships them: the first page, and how many the API gave it (at most 500). */
export interface InitialReviews {
  /** Newest first. */
  reviews: IReview[];
  total: number;
}

export const initialReviewsOf = (all: IReview[]): InitialReviews => ({
  reviews: all.slice(0, REVIEWS_PAGE_SIZE),
  total: all.length,
});

/** The reviews under a station: the build's first page, then all the API gives once it has answered. */
export interface ReviewPages extends InitialReviews {
  /** Whose they are: after a station switch the last station's stay until the new ones arrive. */
  stationId: number;
  stationTitle: string;
  /** How many the visitor wants to see: more than are here while the answer is on its way. */
  wanted: number;
}

export const firstPage = (
  station: Pick<ReviewPages, "stationId" | "stationTitle">,
  { reviews, total }: InitialReviews,
): ReviewPages => ({ ...station, reviews, total, wanted: REVIEWS_PAGE_SIZE });

export const hasMore = ({ reviews, total, wanted }: ReviewPages) =>
  Math.min(wanted, reviews.length) < total;

/** Only the build's first page is here. */
export const isIncomplete = ({ reviews, total }: ReviewPages) => reviews.length < total;

/** The visitor asked for reviews that are not here yet. */
export const isWaiting = (pages: ReviewPages) =>
  isIncomplete(pages) && pages.wanted > pages.reviews.length;

/** Rows to hold the place of the reviews the visitor is waiting for. */
export const placeholdersOf = (pages: ReviewPages) =>
  isWaiting(pages) ? Math.min(pages.wanted, pages.total) - pages.reviews.length : 0;

/** After a click on the button. */
export const withMore = (pages: ReviewPages): ReviewPages => ({
  ...pages,
  wanted: pages.wanted + REVIEWS_PAGE_SIZE,
});

/** After the API's answer: what the visitor asked to see stays, unless the station changed. */
export const withAnswer = (pages: ReviewPages, answer: ReviewPages): ReviewPages =>
  pages.stationId === answer.stationId ? { ...answer, wanted: pages.wanted } : answer;

/** After a request that failed: the station's reviews stay if all are here, else back to the build's. */
export const withoutAnswer = (pages: ReviewPages, built: ReviewPages): ReviewPages =>
  pages.stationId === built.stationId && !isIncomplete(pages) ? pages : built;
