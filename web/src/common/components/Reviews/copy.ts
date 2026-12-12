// The words around a review's optional email and a station's reply, as the API contract
// (backend reviews contract) fixes them, so the website and the app say the same.
export const REVIEW_COPY = {
  emailLabel: "E-mail (opțional)",
  emailHint: "Vă scriem doar dacă stația vă răspunde. Nu îl publicăm.",
  // The API's own words (`INVALID_EMAIL_MESSAGE`), so the form and the API say the same.
  emailInvalid: "Adresa de e-mail nu pare corectă. Verificați-o sau lăsați câmpul gol.",
  replyHeading: "Răspunsul stației",
} as const;

/** Same limit as the API (`SubmitReviewInput.email`). */
export const REVIEW_EMAIL_MAX_LENGTH = 254;
