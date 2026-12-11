import React from "react";
import { REVIEW_COPY, REVIEW_EMAIL_MAX_LENGTH } from "@/components/Reviews/copy";
import styles from "./styles.module.scss";

export const EMAIL_INPUT_ID = "review-email";
const HINT_ID = `${EMAIL_INPUT_ID}-hint`;
const ERROR_ID = `${EMAIL_INPUT_ID}-error`;

interface EmailFieldProps {
  value: string;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  ref?: React.Ref<HTMLInputElement>;
}

/** The reviewer's optional email: label, hint, the field and its error, tied together for screen readers. */
export default function EmailField({ value, error, disabled, onChange, ref }: EmailFieldProps) {
  return (
    <div className={styles.email_section} data-invalid={error ? "" : undefined}>
      <label htmlFor={EMAIL_INPUT_ID} className={styles.label}>
        {REVIEW_COPY.emailLabel}
      </label>
      <p id={HINT_ID} className={styles.hint}>
        {REVIEW_COPY.emailHint}
      </p>
      <input
        ref={ref}
        id={EMAIL_INPUT_ID}
        className={styles.input}
        type="email"
        inputMode="email"
        autoComplete="email"
        autoCapitalize="off"
        spellCheck={false}
        maxLength={REVIEW_EMAIL_MAX_LENGTH}
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${HINT_ID} ${ERROR_ID}` : HINT_ID}
        onChange={(e) => onChange(e.target.value)}
      />
      {error && (
        <p id={ERROR_ID} className={styles.field_error} role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
