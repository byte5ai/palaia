/**
 * Times and counts the way people say them (system.md §3): "2 min ago",
 * "Updated 23 Oct, 15:35", "1 of 9 connected". The exact value goes into a
 * tooltip (`exactTime`), never into the text.
 */
import { formatMessages } from "./format.messages";
import { type Locale, messagesFor } from "./i18n";

function toMs(value: string | number | Date): number {
  if (value instanceof Date) return value.getTime();
  if (typeof value === "number") return value;
  return new Date(value).getTime();
}

/** "just now", "2 min ago", "3 h ago", "2 d ago" for a past moment (an ISO
 * string, a Date, or milliseconds since the epoch), in the page's language
 * (`locale` "de": "vor 2 Min."). */
export function timeAgo(
  value: string | number | Date,
  nowMs = Date.now(),
  locale: Locale = "en",
): string {
  const t = messagesFor(formatMessages, locale);
  const seconds = Math.max(0, (nowMs - toMs(value)) / 1000);
  if (seconds < 60) return t.justNow;
  if (seconds < 3600) return t.minutesAgo(Math.round(seconds / 60));
  if (seconds < 86400) return t.hoursAgo(Math.round(seconds / 3600));
  return t.daysAgo(Math.round(seconds / 86400));
}

/** The earlier name of `timeAgo`, for an ISO timestamp. */
export function formatAge(iso: string, locale: Locale = "en"): string {
  return timeAgo(iso, Date.now(), locale);
}

/** "3 h ago" / "in 5 h" for a time in epoch seconds — past or future. */
export function formatRelative(
  epochSeconds: number,
  nowMs = Date.now(),
  locale: Locale = "en",
): string {
  const t = messagesFor(formatMessages, locale);
  const delta = epochSeconds - nowMs / 1000;
  const seconds = Math.abs(delta);
  let amount: string;
  if (seconds < 60) amount = t.lessThanAMinute;
  else if (seconds < 3600) amount = t.minutes(Math.round(seconds / 60));
  else if (seconds < 86400) amount = t.hours(Math.round(seconds / 3600));
  else amount = t.days(Math.round(seconds / 86400));
  return delta >= 0 ? t.inFuture(amount) : t.inPast(amount);
}

/** `text` as a sentence that ends in one full stop: a German time ends in one
 * already ("vor 3 Min.", issue 1289), so it gets no second one. */
export function fullStop(text: string): string {
  return text.endsWith(".") ? text : `${text}.`;
}

/** "23 Oct, 15:35" in the page's language (`locale`; the browser's own
 * when none is given); the year only when it is not this year. */
export function shortDateTime(
  value: string | number | Date,
  nowMs = Date.now(),
  locale?: Locale,
): string {
  const date = new Date(toMs(value));
  if (Number.isNaN(date.getTime())) return "";
  const sameYear = date.getFullYear() === new Date(nowMs).getFullYear();
  return date.toLocaleString(locale, {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** "23 Oct 2026" — a date without a time. */
export function shortDate(value: string | number | Date, locale?: Locale): string {
  const date = new Date(toMs(value));
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
}

/** The full, exact moment — for a `title` tooltip. */
export function exactTime(value: string | number | Date, locale?: Locale): string {
  const date = new Date(toMs(value));
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(locale);
}

/** "1 memory", "3 memories". */
export function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "10m16s" (the hub's compact form) → "10 min 16 s". */
export function spokenDuration(compact: string, locale: Locale = "en"): string {
  const t = messagesFor(formatMessages, locale);
  const parts: string[] = [];
  for (const [, amount, unit] of compact.matchAll(/(\d+)\s*([dhms])/g)) {
    parts.push(`${amount} ${t.durationUnit(unit)}`);
  }
  return parts.length > 0 ? parts.join(" ") : compact;
}

/** "776 MB", "1.9 GB" ("1,9 GB" in German, "1,9 Go" in French) for bytes of
 * memory, counted in 1024s like the add-ons' limits. Number and unit stay on one line. */
export function memorySize(bytes: number, locale: Locale = "en"): string {
  const mib = bytes / (1024 * 1024);
  const [value, unit] = mib < 1023.5 ? [Math.round(mib), "M"] : [mib / 1024, "G"];
  const number = new Intl.NumberFormat(locale, {
    maximumFractionDigits: 1,
  }).format(value);
  return `${number}\u00a0${unit}${locale === "fr" ? "o" : "B"}`;
}
