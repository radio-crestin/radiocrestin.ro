// The words around a review's optional email and a station's reply, as the API contract
// (backend reviews contract) fixes them, so the website and the app say the same.
export const REVIEW_COPY = {
  emailLabel: "E-mail (opțional)",
  emailHint: "Îți scriem doar dacă postul îți răspunde. Nu publicăm adresa ta.",
  // The API's own words (`INVALID_EMAIL_MESSAGE`), so the form and the API say the same.
  emailInvalid: "Adresa de e-mail nu pare corectă. Verific-o sau lasă câmpul gol.",
  replyHeading: "Răspunsul postului",
} as const;

/** Same limit as the API (`SubmitReviewInput.email`). */
export const REVIEW_EMAIL_MAX_LENGTH = 254;
