// One field of an agreement form, drawn as the approved mock-up draws it: the label (with "(opțional)" when it
// may stay empty), the control, then its error and hint. Text, links, phones, lists, long texts and the tiles.
import type { ReactNode } from "react";
import type { FieldCopy } from "@/components/Contact/copyText";
import type { FieldDef } from "@/components/Contact/schema";
import { OPTIONAL } from "./copy";
import styles from "./form.module.scss";

export const fieldId = (name: string) => `agreement-${name}`;

export interface FieldProps {
  field: FieldDef;
  copy: FieldCopy;
  value: string;
  error?: string;
  required: boolean;
  onChange: (value: string) => void;
  /** Off where an empty field takes another value (a station's contacts take the owner's). */
  markOptional?: boolean;
  /** For screen readers only, where the section's title already says it. */
  hideLabel?: boolean;
}

export const describedBy = (name: string, copy: FieldCopy, error?: string, extra?: string) =>
  [error && `${fieldId(name)}-error`, copy.hint && `${fieldId(name)}-hint`, extra].filter(Boolean).join(" ") ||
  undefined;

/** The label, the control and what's under it; ids tie them together for screen readers. */
export function FieldShell(props: {
  field: FieldDef;
  copy: FieldCopy;
  error?: string;
  required: boolean;
  markOptional?: boolean;
  hideLabel?: boolean;
  children: ReactNode;
}) {
  const { field, copy, error, required, markOptional = true, hideLabel, children } = props;
  const id = fieldId(field.name);
  return (
    <div className={styles.field} data-invalid={error ? "" : undefined} data-half={field.half ? "" : undefined}>
      <label className={hideLabel ? styles.sr_only : styles.label} htmlFor={id}>
        {copy.label}
        {!required && markOptional && <span className={styles.optional}> {OPTIONAL}</span>}
      </label>
      {children}
      {error && (
        <p className={styles.error} id={`${id}-error`} role="alert">
          {error}
        </p>
      )}
      {copy.hint && (
        <p className={styles.hint} id={`${id}-hint`}>
          {copy.hint}
        </p>
      )}
    </div>
  );
}

const INPUT_TYPES: Partial<Record<FieldDef["type"], string>> = { email: "email", url: "url", tel: "tel" };
const INPUT_MODES: Partial<Record<FieldDef["type"], "email" | "url" | "tel">> = { email: "email", url: "url", tel: "tel" };

/** The titular's type: three tiles in a row, a dot and a name with an example line under it. */
function ChoiceTiles({ field, copy, value, error, onChange }: FieldProps) {
  const id = fieldId(field.name);
  return (
    <fieldset className={`${styles.field} ${styles.types_field}`} data-invalid={error ? "" : undefined}>
      <legend className={styles.sr_only}>{copy.label}</legend>
      <div className={styles.types} aria-describedby={error ? `${id}-error` : undefined}>
        {field.options!.map((option, index) => (
          <label key={option}>
            <input
              type="radio"
              name={field.name}
              id={index === 0 ? id : undefined}
              value={option}
              checked={value === option}
              aria-invalid={error ? true : undefined}
              onChange={() => onChange(option)}
            />
            {copy.options?.[option] ?? option}
            {copy.optionHints?.[option] && <small>{copy.optionHints[option]}</small>}
          </label>
        ))}
      </div>
      {error && (
        <p className={styles.error} id={`${id}-error`} role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}

export default function FormField(props: FieldProps) {
  const { field, copy, value, error, required, onChange } = props;
  if (field.type === "choice") return <ChoiceTiles {...props} />;
  const common = {
    id: fieldId(field.name),
    name: field.name,
    className: styles.input,
    value,
    "aria-invalid": error ? true : undefined,
    "aria-required": required || undefined,
    "aria-describedby": describedBy(field.name, copy, error),
  };
  let control: ReactNode;
  if (field.type === "textarea") {
    control = (
      <textarea
        {...common}
        rows={field.rows ?? 4}
        maxLength={field.maxLength}
        placeholder={copy.placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  } else if (field.type === "select") {
    control = (
      <select {...common} onChange={(e) => onChange(e.target.value)}>
        <option value="">{copy.placeholder ?? "Alegeți…"}</option>
        {field.options!.map((option) => (
          <option key={option} value={option}>
            {copy.options?.[option] ?? option}
          </option>
        ))}
      </select>
    );
  } else {
    control = (
      <input
        {...common}
        type={INPUT_TYPES[field.type] ?? "text"}
        inputMode={INPUT_MODES[field.type]}
        autoComplete="off"
        spellCheck={field.type === "text" ? undefined : false}
        maxLength={field.maxLength}
        placeholder={copy.placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  return <FieldShell {...props}>{control}</FieldShell>;
}

