import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { captureExceptionMock } = vi.hoisted(() => ({ captureExceptionMock: vi.fn() }));
vi.mock("@/utils/posthog", () => ({ captureException: captureExceptionMock }));

import { submitReview } from "@/services/submitReview";

const review = { station_id: 7, stars: 5, message: "Frumos", user_identifier: "user_1" };

const reply = (status: number, body: unknown): Response =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => (typeof body === "string" ? JSON.parse(body) : body),
  }) as unknown as Response;

const saved = {
  data: {
    submit_review: {
      __typename: "SubmitReviewResponse",
      success: true,
      created: true,
      message: "Review created successfully",
      review: { id: 1, station_id: 7, stars: 5, message: "Frumos", created_at: "", updated_at: "" },
    },
  },
};

let fetchMock: ReturnType<typeof vi.fn>;
const answer = (response: Response) => {
  fetchMock = vi.fn(async () => response);
  (globalThis as any).fetch = fetchMock;
};
const sentBody = () => JSON.parse(fetchMock.mock.calls[0][1].body);

beforeEach(() => captureExceptionMock.mockReset());
afterEach(() => vi.restoreAllMocks());

describe("submitReview: the optional email", () => {
  it("sends the email, trimmed", async () => {
    answer(reply(200, saved));
    const result = await submitReview({ ...review, email: "  ana@exemplu.ro " });
    expect(sentBody()).toEqual({ ...review, email: "ana@exemplu.ro" });
    expect(result.success).toBe(true);
  });

  it("leaves it out when empty, so an update keeps the one given before", async () => {
    answer(reply(200, saved));
    await submitReview({ ...review, email: "   " });
    expect(sentBody()).toEqual(review);
    expect("email" in sentBody()).toBe(false);
  });

  it("turns the API's 400 for the email into an error on that field, in the API's words", async () => {
    answer(reply(400, { error: "Adresa de e-mail nu este validă.", field: "email" }));
    const result = await submitReview({ ...review, email: "ana@exemplu" });
    expect(result).toEqual({ success: false, error: "Adresa de e-mail nu este validă.", field: "email" });
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("keeps the general error for any other 400", async () => {
    answer(reply(400, { error: "Invalid request" }));
    const result = await submitReview(review);
    expect(result.success).toBe(false);
    expect(result.field).toBeUndefined();
    expect(result.error).toBe("Nu am putut trimite recenzia. Încearcă din nou.");
  });

  it("keeps the general error when a 400 is not JSON", async () => {
    answer(reply(400, "<html>Bad Request</html>"));
    const result = await submitReview(review);
    expect(result).toMatchObject({ success: false });
    expect(result.field).toBeUndefined();
  });
});

describe("submitReview: a review the API did not save", () => {
  it("is not reported as sent (success: false), and the listener reads Romanian", async () => {
    answer(
      reply(200, {
        data: {
          submit_review: {
            __typename: "SubmitReviewResponse",
            success: false,
            created: false,
            message: "Too many requests; try again later.",
          },
        },
      }),
    );
    const result = await submitReview(review);
    expect(result.success).toBe(false);
    expect(result.error).toBe("Nu am putut trimite recenzia. Încearcă din nou.");
  });
});
