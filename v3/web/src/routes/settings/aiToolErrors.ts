/**
 * Errors from `/api/ai-tools/*` (SPEC-701): the REST answer's JSON body and
 * the sign-in terminal's `{"type":"error"}` frame both carry a stable
 * `code` and a plain `detail`. The hub's `detail` is shown as it is; without
 * one, the code's own message in the page's language; an unknown code gets
 * a general message. A failure without any answer (the hub unreachable)
 * keeps the dashboard's usual wording.
 */
import { ApiError } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { type Locale, messagesFor } from "../../lib/i18n";
import { aiToolErrorMessages } from "./AiTools.messages";

type ErrorCode = Exclude<keyof typeof aiToolErrorMessages.byLocale.en, "unknown">;

/** The message for an error body or frame: `{code?, detail?, message?}`. */
export function aiToolErrorText(body: unknown, locale: Locale): string {
  const t = messagesFor(aiToolErrorMessages, locale);
  const { code, detail, message } = (typeof body === "object" && body !== null ? body : {}) as {
    code?: unknown;
    detail?: unknown;
    message?: unknown;
  };
  if (typeof detail === "string" && detail.trim()) return detail;
  if (typeof message === "string" && message.trim()) return message;
  if (typeof code === "string" && code !== "unknown" && Object.hasOwn(t, code)) {
    return t[code as ErrorCode];
  }
  return t.unknown;
}

/** The message for a failed `/api/ai-tools/*` call. */
export function aiToolError(err: unknown, locale: Locale): string {
  if (err instanceof ApiError && typeof err.body === "object" && err.body !== null) {
    return aiToolErrorText(err.body, locale);
  }
  return describeApiError(err, locale);
}
