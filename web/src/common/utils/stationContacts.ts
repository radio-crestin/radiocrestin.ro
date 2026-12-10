/**
 * Links for a station's public phone and WhatsApp, as the station wrote them
 * ("0264 123 456", "+40 712 345 678"). Both are optional: null when the number
 * is missing or too short to dial.
 */

const MIN_DIGITS = 6;

/** "tel:" with the digits and a leading +, which every phone dialer accepts. */
export function phoneUrl(number: string | null | undefined): string | null {
  const dialable = (number ?? "").trim().replace(/(?!^\+)[^\d]/g, "");
  return dialable.replace("+", "").length >= MIN_DIGITS ? `tel:${dialable}` : null;
}

/**
 * wa.me wants the country code and the number, digits only. "+40 …" and
 * "0040 …" already carry it; a Romanian number written from home ("0712 …")
 * gets 40, since the stations are Romanian.
 */
export function whatsappUrl(number: string | null | undefined): string | null {
  const written = (number ?? "").trim();
  const digits = written.replace(/\D/g, "");
  const international = written.startsWith("+")
    ? digits
    : digits.startsWith("00")
      ? digits.slice(2)
      : digits.startsWith("0")
        ? `40${digits.slice(1)}`
        : digits;
  return international.length >= MIN_DIGITS ? `https://wa.me/${international}` : null;
}
