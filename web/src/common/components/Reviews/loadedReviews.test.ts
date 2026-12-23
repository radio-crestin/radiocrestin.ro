// The reviews the page has loaded, which the modal opens with.
import { beforeEach, expect, it, vi } from "vitest";
import type { IReview } from "@/models/Station";

const getStationReviews = vi.hoisted(() => vi.fn());
vi.mock("@/services/getStations", () => ({ getStationReviews }));

const reviews = [{ id: 1, stars: 5 }] as IReview[];

let page: typeof import("./loadedReviews");
beforeEach(async () => {
  vi.resetModules();
  page = await import("./loadedReviews");
});

it("has none before the API answers", () => {
  expect(page.loadedReviews(18)).toBeUndefined();
});

it("keeps a station's reviews, and only for that station", async () => {
  getStationReviews.mockResolvedValueOnce(reviews);
  expect(await page.loadReviews(18)).toBe(reviews);
  expect(page.loadedReviews(18)).toBe(reviews);
  expect(page.loadedReviews(21)).toBeUndefined();
});

it("keeps them when a later request fails", async () => {
  getStationReviews.mockResolvedValueOnce(reviews).mockResolvedValueOnce([]);
  await page.loadReviews(18);
  expect(await page.loadReviews(18)).toEqual([]);
  expect(page.loadedReviews(18)).toBe(reviews);
});
