import { CONSTANTS } from "@/constants/constants";
import { captureException } from "@/utils/posthog";
import type { IReview } from "@/models/Station";

interface SubmitReviewInput {
  station_id: number;
  message: string;
  stars: number;
  user_identifier: string;
  /** Optional: kept only to send the reviewer the station's reply. */
  email?: string;
}

interface SubmitReviewSuccessResponse {
  __typename: "SubmitReviewResponse";
  created: boolean;
  message: string;
  success: boolean;
  review: IReview;
}

interface SubmitReviewErrorResponse {
  __typename: "OperationInfo";
  messages: {
    code: string;
    field: string;
    kind: string;
    message: string;
  }[];
}

type SubmitReviewResponse = SubmitReviewSuccessResponse | SubmitReviewErrorResponse;

const GENERIC_ERROR = "A apărut o eroare la trimiterea recenziei. Vă rugăm încercați din nou.";

export interface SubmitReviewResult {
  success: boolean;
  data?: SubmitReviewResponse;
  error?: string;
  /** The form field the error belongs to; only "email" for now. */
  field?: "email";
}

const requestBody = ({ email, ...review }: SubmitReviewInput) => {
  const trimmedEmail = email?.trim();
  // Left out when empty: an update without an email keeps the one given before.
  return trimmedEmail ? { ...review, email: trimmedEmail } : review;
};

/** The API's 400 for a bad email: `{"error": "<Romanian message>", "field": "email"}`. */
const emailRejection = async (response: Response): Promise<SubmitReviewResult | null> => {
  if (response.status !== 400) return null;
  const body = await response.json().catch(() => null);
  if (body?.field !== "email" || typeof body.error !== "string") return null;
  return { success: false, error: body.error, field: "email" };
};

export const submitReview = async (input: SubmitReviewInput): Promise<SubmitReviewResult> => {
  try {
    const response = await fetch(CONSTANTS.REVIEWS_API_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(requestBody(input)),
    });

    if (!response.ok) {
      const rejection = await emailRejection(response);
      if (rejection) return rejection;
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const result = await response.json();

    const submitReviewData = result.data?.submit_review as SubmitReviewResponse | undefined;

    if (!submitReviewData) {
      return {
        success: false,
        error: "A apărut o eroare la trimiterea recenziei",
      };
    }

    if (submitReviewData.__typename === "OperationInfo") {
      return {
        success: false,
        error: submitReviewData.messages[0]?.message || "A apărut o eroare la trimiterea recenziei",
      };
    }

    // Nothing was saved (rate limit, a too long message…); the API words these in English.
    if (submitReviewData.success === false) {
      return { success: false, error: GENERIC_ERROR };
    }

    return {
      success: true,
      data: submitReviewData,
    };
  } catch (error) {
    captureException(error, "Submit review error");

    return {
      success: false,
      error: GENERIC_ERROR,
    };
  }
};
