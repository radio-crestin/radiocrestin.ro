// The reviews a page shows at first and the ones behind "Vezi mai multe recenzii": the server's
// markup, and the button's states. Scrolling (which brings the modal's) and focus are checked in the browser.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { IReview } from "@/models/Station";
import Star from "@/icons/Star";
import Rating from "@/components/Rating";
import ReviewsListModal from "./ReviewsListModal";
import {
  firstPage,
  hasMore,
  initialReviewsOf,
  isIncomplete,
  isWaiting,
  placeholdersOf,
  REVIEWS_PAGE_SIZE,
  withAnswer,
  withMore,
  withoutAnswer,
} from "./reviewPages";
import StationReviewsSection from "./StationReviewsSection";

const reviewsOf = (count: number, stars = 5): IReview[] =>
  Array.from({ length: count }, (_, i) => ({
    id: count - i,
    station_id: 18,
    stars,
    message: `Recenzia ${count - i}`,
    created_at: "2026-12-10T09:00:00Z",
    updated_at: "2026-12-10T09:00:00Z",
  }));

const GOSEN = { stationId: 18, stationTitle: "Radio Gosen" };
const ELDAD = { stationId: 21, stationTitle: "Radio Eldad" };
const answer = (station: typeof GOSEN, count: number) =>
  firstPage(station, { reviews: reviewsOf(count), total: count });

describe("a station's reviews, a page at a time", () => {
  it("starts with the build's first page and knows there are more", () => {
    const built = initialReviewsOf(reviewsOf(500));
    expect(built.reviews).toHaveLength(REVIEWS_PAGE_SIZE);
    expect(built.reviews[0].id).toBe(500);
    expect(built.total).toBe(500);
    const pages = firstPage(GOSEN, built);
    expect(hasMore(pages)).toBe(true);
    expect(isWaiting(pages)).toBe(false);
  });

  it("has no more when they all fit on the first page", () => {
    expect(hasMore(firstPage(GOSEN, initialReviewsOf(reviewsOf(REVIEWS_PAGE_SIZE))))).toBe(false);
    expect(hasMore(firstPage(GOSEN, initialReviewsOf(reviewsOf(REVIEWS_PAGE_SIZE + 1))))).toBe(true);
    expect(hasMore(firstPage(GOSEN, initialReviewsOf([])))).toBe(false);
  });

  it("shows a page more per click, to the last review", () => {
    let pages = answer(GOSEN, 60);
    pages = withMore(pages);
    expect(pages.wanted).toBe(48);
    expect(hasMore(pages)).toBe(true);
    pages = withMore(pages);
    expect(hasMore(pages)).toBe(false);
    expect(isWaiting(pages)).toBe(false);
  });

  it("waits after a click that came before the answer, then shows what was asked for", () => {
    let pages = withMore(firstPage(GOSEN, initialReviewsOf(reviewsOf(500))));
    expect(isWaiting(pages)).toBe(true);
    expect(hasMore(pages)).toBe(true);
    pages = withAnswer(pages, answer(GOSEN, 501));
    expect(isWaiting(pages)).toBe(false);
    expect(pages.wanted).toBe(48);
    expect(pages.total).toBe(501);
  });

  it("keeps the button while it waits for the last few reviews", () => {
    const pages = withMore(firstPage(GOSEN, initialReviewsOf(reviewsOf(30))));
    expect(isWaiting(pages)).toBe(true);
    expect(hasMore(pages)).toBe(true);
    expect(hasMore(withAnswer(pages, answer(GOSEN, 30)))).toBe(false);
  });

  it("holds the place of the reviews it waits for, and only of those", () => {
    const built = firstPage(GOSEN, initialReviewsOf(reviewsOf(500)));
    expect(placeholdersOf(built)).toBe(0);
    expect(placeholdersOf(withMore(built))).toBe(REVIEWS_PAGE_SIZE);
    expect(placeholdersOf(withMore(firstPage(GOSEN, initialReviewsOf(reviewsOf(30)))))).toBe(6);
    expect(placeholdersOf(withMore(answer(GOSEN, 30)))).toBe(0);
  });

  it("goes back to the build's page when the request failed, and stops waiting", () => {
    const built = firstPage(GOSEN, initialReviewsOf(reviewsOf(500)));
    const pages = withoutAnswer(withMore(built), built);
    expect(isWaiting(pages)).toBe(false);
    expect(hasMore(pages)).toBe(true);
    expect(isIncomplete(pages)).toBe(true); // so the next click asks again
  });

  it("keeps a station's loaded reviews when asking for them again failed", () => {
    const loaded = withMore(answer(GOSEN, 500));
    expect(withoutAnswer(loaded, firstPage(GOSEN, initialReviewsOf(reviewsOf(500))))).toBe(loaded);
    // Another station's don't stay under this one's name
    const eldad = firstPage(ELDAD, initialReviewsOf([]));
    expect(withoutAnswer(loaded, eldad)).toBe(eldad);
  });

  it("starts over after a station switch", () => {
    const pages = withMore(withMore(answer(GOSEN, 500)));
    expect(withAnswer(pages, answer(ELDAD, 262)).wanted).toBe(REVIEWS_PAGE_SIZE);
  });

  it("knows whether a click needs the API: only the first page is here until it answers", () => {
    expect(isIncomplete(firstPage(GOSEN, initialReviewsOf(reviewsOf(500))))).toBe(true);
    expect(isIncomplete(answer(GOSEN, 500))).toBe(false);
  });
});

describe("the reviews in the page's HTML", () => {
  const render = (count: number) =>
    renderToStaticMarkup(
      createElement(StationReviewsSection, {
        ...GOSEN,
        stationSlug: "radio-gosen",
        initialReviews: initialReviewsOf(reviewsOf(count)),
      }),
    );

  it("are the first page, with the button, so nothing moves when the API answers", () => {
    const html = render(500);
    expect(html.match(/<time/g)).toHaveLength(REVIEWS_PAGE_SIZE);
    expect(html).toContain(">Recenzia 500</p>");
    expect(html).toContain(">Recenzia 477</p>");
    expect(html).not.toContain("Recenzia 476<");
    expect(html).toMatch(/<button[^>]*>Vezi mai multe recenzii<\/button>/);
  });

  it("have no button when that is all of them", () => {
    const html = render(REVIEWS_PAGE_SIZE);
    expect(html.match(/<time/g)).toHaveLength(REVIEWS_PAGE_SIZE);
    expect(html).not.toContain("Vezi mai multe recenzii");
  });
});

describe("the reviews modal", () => {
  it("shows the first page and counts every review in its bars", () => {
    const html = renderToStaticMarkup(
      createElement(ReviewsListModal, {
        onClose: () => {},
        onWriteReview: () => {},
        stationTitle: "Radio Gosen",
        // The 1-star ones come after the first page
        reviews: [...reviewsOf(40), ...reviewsOf(10, 1).map((r) => ({ ...r, id: -r.id }))],
        reviewsStats: { number_of_reviews: 50, average_rating: 4.2 },
      }),
    );
    expect(html.match(/<time/g)).toHaveLength(REVIEWS_PAGE_SIZE);
    expect(html).not.toContain("Vezi mai multe recenzii"); // scrolling brings the rest
    expect(html.match(/width:[\d.]+%/g)).toEqual(["width:100%", "width:0%", "width:0%", "width:0%", "width:25%"]);
  });

  const loading = (total: number) =>
    renderToStaticMarkup(
      createElement(ReviewsListModal, {
        onClose: () => {},
        onWriteReview: () => {},
        stationTitle: "Radio Gosen",
        reviews: [],
        reviewsStats: { number_of_reviews: total, average_rating: total && 4.8 },
        isLoading: true,
      }),
    );
  const placeholders = (html: string) => html.match(/class="[^"]*skeleton_date/g)?.length ?? 0;

  it("holds the place of the reviews on their way, so it doesn't grow when they arrive", () => {
    expect(placeholders(loading(653))).toBe(12);
    expect(placeholders(loading(2))).toBe(2);
  });

  it("says at once that a station has no reviews", () => {
    const html = loading(0);
    expect(placeholders(html)).toBe(0);
    expect(html).toContain("Încă nu sunt recenzii");
  });
});

describe("stars", () => {
  it("are one element in a review, with a name", () => {
    const html = renderToStaticMarkup(createElement(Rating, { stars: 4, className: "" }));
    expect(html).toMatch(/^<span role="img" aria-label="4 din 5 stele" class="[^"]*"><\/span>$/);
  });

  it("have a gradient only when partly filled", () => {
    const star = (fillWidth: number) => renderToStaticMarkup(createElement(Star, { fillWidth, height: 16 }));
    expect(star(1)).toContain('fill="#ED8A19"');
    expect(star(0)).toContain('fill="white"');
    expect(star(1) + star(0)).not.toContain("linearGradient");
    expect(star(0.8)).toContain('<stop offset="80%" stop-color="#ED8A19">');
  });

  it("look the same drawn by Star and by the stylesheet of Rating", () => {
    const path = / d="([^"]+)"/.exec(renderToStaticMarkup(createElement(Star, { fillWidth: 1, height: 16 })))![1];
    expect(readFileSync("src/common/components/Rating/styles.module.scss", "utf8")).toContain(`"${path}"`);
  });
});
