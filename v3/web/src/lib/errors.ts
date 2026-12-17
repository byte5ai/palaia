/**
 * SPEC-504 first-run funnel audit finding: every network-failure fallback
 * in the wizard/connect flow used to read "Could not reach the hub." or
 * "Could not create the vault — check the hub's own logs." — true, but
 * neither one names a fix a first-timer can actually act on ("logs" is
 * jargon a non-developer does not know how to find). One shared helper so
 * the fix wording lives in one place: a server-sent `detail` string (every
 * server-side error on the funnel path already names its own fix — see
 * `palaia_hub.vault.errors.VaultConfigError`'s call sites) is trusted
 * as-is; a network failure (no response at all — the hub is down, or the
 * browser is pointed at the wrong address) gets a concrete next step
 * instead of a dead end.
 */
import { ApiError } from "./api/client";
import { errorMessages } from "./errors.messages";
import { DEFAULT_LOCALE, type Locale, messagesFor } from "./i18n";

/** A user-facing message for `err`, always ending in something to try next,
 * in `locale` (issue 704). A server-sent `detail` stays as the hub wrote it:
 * the hub answers in the language the API client asked for (issue 718). */
export function describeApiError(err: unknown, locale: Locale = DEFAULT_LOCALE): string {
  const t = messagesFor(errorMessages, locale);
  if (err instanceof ApiError) {
    const body = err.body as { detail?: string } | undefined;
    if (body?.detail) return body.detail;
    return t.unexpected(err.status);
  }
  return t.unreachable;
}

/** A save's failure in one line (issue 1103). A refused write carries the
 * hub's own sentence (`detail`); a malformed one carries a list of field
 * errors, whose messages are joined. */
export function describeSaveError(err: unknown, locale: Locale = DEFAULT_LOCALE): string {
  if (err instanceof ApiError) {
    const detail = (err.body as { detail?: unknown } | undefined)?.detail;
    if (Array.isArray(detail)) {
      const lines = detail
        .map((item) =>
          typeof item === "object" && item !== null && "msg" in item
            ? String((item as { msg: unknown }).msg).replace(/^Value error, /, "")
            : "",
        )
        .filter(Boolean);
      if (lines.length > 0) return lines.join(" ");
    }
  }
  return describeApiError(err, locale);
}
