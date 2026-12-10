import { FieldShell, inputId } from "@/components/Contact/Field";
import type { FieldCopy } from "@/components/Contact/copyText";
import type { FieldDef } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import { AGREEMENT_COPY } from "./copy";
import styles from "./styles.module.scss";

interface Props {
  field: FieldDef;
  copy: FieldCopy;
  value: string;
  /** The station's phone number, shown (and sent) while WhatsApp is on it. */
  phone: string;
  sameAsPhone: boolean;
  error?: string;
  required: boolean;
  onChange: (value: string) => void;
  onSameAsPhoneChange: (same: boolean) => void;
  /** The tick's text: "the same number as the station's phone" by default. */
  sameLabel?: string;
}

/** The WhatsApp number, or a tick for "the same as the station's phone" (above the input, where a hint
 * would be, so the input lines up with the phone's beside it). */
export default function WhatsAppField(props: Props) {
  const { field, copy, value, phone, sameAsPhone, error, required, onChange, onSameAsPhoneChange } = props;
  const sameLabel = props.sameLabel ?? AGREEMENT_COPY.whatsappSame;
  const id = inputId(field.name);
  const describedBy = [copy.hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ");
  return (
    <FieldShell field={field} copy={copy} error={sameAsPhone ? undefined : error} required={required}>
      <label className={styles.same_as_phone}>
        <input
          type="checkbox"
          name={`${field.name}_same`}
          checked={sameAsPhone}
          onChange={(event) => onSameAsPhoneChange(event.target.checked)}
        />
        {sameLabel}
      </label>
      <input
        id={id}
        name={field.name}
        type="tel"
        inputMode="tel"
        autoComplete="off"
        className={contactStyles.input}
        maxLength={field.maxLength}
        placeholder={copy.placeholder}
        value={sameAsPhone ? phone : value}
        disabled={sameAsPhone}
        aria-invalid={error && !sameAsPhone ? true : undefined}
        aria-describedby={describedBy || undefined}
        onChange={(event) => onChange(event.target.value)}
      />
    </FieldShell>
  );
}
