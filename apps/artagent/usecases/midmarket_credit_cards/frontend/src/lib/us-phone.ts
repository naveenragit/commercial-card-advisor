// US (NANP) phone number helpers. The demo only dials US numbers, so the
// operator enters the 10 significant digits (3-digit area code + 7-digit
// local number) and the +1 country code is added automatically on dial.

/** Reduce any input to at most 10 US significant digits, dropping a leading country-code 1. */
export function usPhoneDigits(input: string): string {
  let digits = input.replace(/\D/g, "");
  if (digits.length > 10 && digits.startsWith("1")) {
    digits = digits.slice(1);
  }
  return digits.slice(0, 10);
}

/** Progressive display format: "", "303", "(303) 555", "(303) 555-0123". */
export function formatUsPhone(input: string): string {
  const digits = usPhoneDigits(input);
  const area = digits.slice(0, 3);
  const prefix = digits.slice(3, 6);
  const line = digits.slice(6, 10);
  if (digits.length <= 3) return area;
  if (digits.length <= 6) return `(${area}) ${prefix}`;
  return `(${area}) ${prefix}-${line}`;
}

/** Valid NANP number: area code and exchange both start 2-9, 10 digits total. */
export function isValidUsPhone(input: string): boolean {
  return /^[2-9]\d{2}[2-9]\d{6}$/.test(usPhoneDigits(input));
}

/** Build the E.164 target (+1XXXXXXXXXX) from a US input. */
export function toE164Us(input: string): string {
  return `+1${usPhoneDigits(input)}`;
}
