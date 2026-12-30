/**
 * What a restricted field accepts (docs/design/system.md §2.1). One place for
 * every rule, so two fields of one kind never behave differently.
 */

const SPELLED: Record<string, string> = { ä: "ae", ö: "oe", ü: "ue", ß: "ss", æ: "ae", ø: "o", œ: "oe" };

/** `raw` as a technical name: what the hub accepts, or "". */
export function toName(raw: string, { underscore = false, max }: { underscore?: boolean; max: number }): string {
  const plain = raw
    .normalize("NFC")
    .toLowerCase()
    .replace(/[äöüßæøœ]/g, (letter) => SPELLED[letter] ?? letter)
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/\s+/g, "-");
  return (underscore ? plain : plain.replace(/_/g, "-"))
    .replace(/[^a-z0-9_-]+/g, "")
    .replace(/^[-_]+/, "")
    .slice(0, max);
}

/** `raw` without what is no part of a number: spaces, letters, a currency.
 * A sign, a point, a comma or an exponent stays. Dropping it would make
 * another number of it (25 out of 2.5), so the field says what is wrong. */
export function toNumberText(raw: string): string {
  return /\d[eE][-+]?\d/.test(raw) ? raw.replace(/\s+/g, "") : raw.replace(/[^\d.,+-]+/g, "");
}

/** Whether `text` is an amount of 0 or more, with at most one decimal point or comma. */
export function isAmount(text: string): boolean {
  return /^(\d+([.,]\d*)?|[.,]\d+)$/.test(text.trim()) && twoAmounts(text) === null;
}

/** The two readings of an amount such as "1,000", where the separator can
 * mark thousands or decimals (issue 1362); `null` when there is only one. */
export function twoAmounts(text: string): { whole: string; decimal: string } | null {
  const found = /^([1-9]\d{0,2})([.,])(\d{3})$/.exec(text.trim());
  if (!found) return null;
  const [, front, separator, back] = found as unknown as [string, string, string, string];
  // Never three digits again, or the suggestion would be asked about too.
  const digits = back.replace(/0$/, "");
  return {
    whole: front + back,
    decimal: `${front}${separator}${digits.length === 3 ? `${digits}0` : digits}`,
  };
}

/** The amount in `text`: `null` when it is empty, `NaN` when it is none. */
export function amountOf(text: string): number | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  return isAmount(trimmed) ? Number(trimmed.replace(",", ".")) : Number.NaN;
}

/** `value` as an amount field shows it, never in a way it would ask about. */
export function amountText(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  return twoAmounts(String(value))?.decimal ?? String(value);
}

/** The whole number in `text` if it lies between `min` and `max`, else `null`. */
export function wholeNumber(text: string, min: number, max = Number.MAX_SAFE_INTEGER): number | null {
  if (!/^\d+$/.test(text.trim())) return null;
  const value = Number(text);
  return value >= min && value <= max ? value : null;
}

/** Whether `text` is a complete web address. */
export function isWebAddress(text: string, httpsOnly = false): boolean {
  try {
    const url = new URL(text.trim());
    return (url.protocol === "https:" || (!httpsOnly && url.protocol === "http:")) && url.hostname !== "";
  } catch {
    return false;
  }
}
