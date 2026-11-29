import { useCallback } from "react";

import { useToast } from "../components/Toast";
import { clipboardMessages } from "./clipboard.messages";
import { copyText, type CopyOutcome } from "./clipboard";
import { DEFAULT_LOCALE, type Locale, messagesFor, useLocale } from "./i18n";

/** What to say after a copy: `copied` when the text is on the clipboard,
 * `failed` when nothing worked. `select` is the visible text to select for
 * the person when copying is impossible (see `copyText`). */
export interface CopySay {
  copied: string;
  failed: string;
  select?: Element | null;
}

/** Copy `text` and say how it went in a toast — for code outside a component. */
export async function copyAndTell(
  toast: { show: (message: string) => void },
  text: string,
  say: CopySay,
  locale: Locale = DEFAULT_LOCALE,
): Promise<CopyOutcome> {
  const outcome = await copyText(text, { select: say.select });
  toast.show(
    outcome === "copied"
      ? say.copied
      : outcome === "selected"
        ? messagesFor(clipboardMessages, locale).selected
        : say.failed,
  );
  return outcome;
}

/** `copyAndTell` for a component, in the page's language. */
export function useCopy() {
  const toast = useToast();
  const locale = useLocale();
  return useCallback(
    (text: string, say: CopySay) => copyAndTell(toast, text, say, locale),
    [toast, locale],
  );
}
