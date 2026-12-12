import { isEmail } from "@/components/Contact/schema";
import { REVIEW_COPY, REVIEW_EMAIL_MAX_LENGTH } from "@/components/Reviews/copy";

/**
 * The error to show under the optional email, or undefined when it can be sent: empty is fine.
 * The API checks it again and answers a 400 with `field: "email"` for what this lets through.
 */
export const reviewEmailError = (value: string): string | undefined => {
  const email = value.trim();
  if (!email) return undefined;
  const valid = email.length <= REVIEW_EMAIL_MAX_LENGTH && isEmail(email);
  return valid ? undefined : REVIEW_COPY.emailInvalid;
};
