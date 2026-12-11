import { AGREEMENT_COPY } from "./copy";
import { describedBy, FieldShell, fieldId, type FieldProps } from "./FormField";
import { Check } from "./parts";
import styles from "./form.module.scss";

interface Props extends FieldProps {
  /** The phone number beside it, shown (and sent) while WhatsApp is on it. */
  phone: string;
  sameAsPhone: boolean;
  onSameAsPhoneChange: (same: boolean) => void;
}

/** The WhatsApp number, with a tick under it for "the same number as the phone". */
export default function WhatsAppField(props: Props) {
  const { field, copy, value, phone, sameAsPhone, error, onChange, onSameAsPhoneChange } = props;
  const shownError = sameAsPhone ? undefined : error;
  return (
    <FieldShell {...props} error={shownError}>
      <input
        id={fieldId(field.name)}
        name={field.name}
        type="tel"
        inputMode="tel"
        autoComplete="off"
        className={styles.input}
        maxLength={field.maxLength}
        placeholder={copy.placeholder}
        value={sameAsPhone ? phone : value}
        disabled={sameAsPhone}
        aria-invalid={shownError ? true : undefined}
        aria-describedby={describedBy(field.name, copy, shownError)}
        onChange={(event) => onChange(event.target.value)}
      />
      <Check name={`${field.name}_same`} checked={sameAsPhone} onChange={onSameAsPhoneChange} small>
        {AGREEMENT_COPY.whatsappSame}
      </Check>
    </FieldShell>
  );
}
