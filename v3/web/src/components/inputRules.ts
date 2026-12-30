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
  return /^(\d+([.,]\d*)?|[.,]\d+)$/.test(text.trim());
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
