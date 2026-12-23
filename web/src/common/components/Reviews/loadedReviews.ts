import type { IReview } from "@/models/Station";
import { getStationReviews } from "@/services/getStations";

/** The last answer with reviews: the page's section asks at load, so the modal opens with them. */
let latest: { stationId: number; reviews: IReview[] } | null = null;

/** The station's reviews, if the page has them already. */
export const loadedReviews = (stationId: number): IReview[] | undefined =>
  latest?.stationId === stationId ? latest.reviews : undefined;

/** Asks the API; [] for "no reviews" and "fetch failed" alike, which leaves the ones here in place. */
export const loadReviews = async (stationId: number): Promise<IReview[]> => {
  const reviews = await getStationReviews(stationId);
  if (reviews.length > 0) latest = { stationId, reviews };
  return reviews;
};
