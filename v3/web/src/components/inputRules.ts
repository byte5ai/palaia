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

/** Only the digits of `raw`. */
export function toDigits(raw: string): string {
  return raw.replace(/\D+/g, "");
}

/** `raw` as an amount: digits with at most one decimal point or comma. */
export function toAmount(raw: string): string {
  const kept = raw.replace(/[^\d.,]+/g, "");
  const at = kept.search(/[.,]/);
  return at < 0 ? kept : kept.slice(0, at + 1) + kept.slice(at + 1).replace(/[.,]/g, "");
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
