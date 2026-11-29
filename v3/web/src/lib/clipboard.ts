/**
 * Copying text from a click — the one way the dashboard does it (issues 703,
 * 704). The private dashboard is served over plain HTTP on the tailnet,
 * which is not a secure context: there `navigator.clipboard` does not exist
 * (browsers offer it only on HTTPS and localhost), and calling it threw or
 * ended in "Couldn't copy". So, in order:
 *
 * 1. the Clipboard API, where the page is a secure context;
 * 2. a hidden textarea and `document.execCommand("copy")` — deprecated, but
 *    the way browsers still copy outside a secure context, as long as it
 *    runs inside the click that asked for it (it does: nothing is awaited
 *    before it on plain HTTP);
 * 3. selecting the visible text (`select`), so Ctrl+C / ⌘C copies it.
 */

export type CopyOutcome = "copied" | "selected" | "failed";

export async function copyText(
  text: string,
  options: { select?: Element | null } = {},
): Promise<CopyOutcome> {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return "copied";
    } catch {
      // Refused (no permission, page not focused): the older way may still work.
    }
  }
  if (copyWithTextarea(text)) return "copied";
  if (options.select && selectContents(options.select)) return "selected";
  return "failed";
}

function copyWithTextarea(text: string): boolean {
  if (typeof document.execCommand !== "function") return false;
  const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  // A modal dialog keeps the focus inside itself, so the textarea goes into
  // the dialog the click came from.
  const host = active?.closest('dialog, [role="dialog"]') ?? document.body;
  const area = document.createElement("textarea");
  area.value = text;
  area.readOnly = true;
  area.tabIndex = -1;
  area.setAttribute("aria-hidden", "true");
  Object.assign(area.style, {
    position: "fixed",
    top: "0",
    left: "0",
    width: "1px",
    height: "1px",
    padding: "0",
    border: "0",
    opacity: "0",
    pointerEvents: "none",
  });
  const selection = document.getSelection();
  const ranges = selection
    ? Array.from({ length: selection.rangeCount }, (_, i) => selection.getRangeAt(i))
    : [];
  host.appendChild(area);
  let copied: boolean;
  try {
    area.focus({ preventScroll: true });
    area.select();
    // iOS Safari selects nothing with select() alone.
    area.setSelectionRange(0, text.length);
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  } finally {
    area.remove();
    if (selection) {
      selection.removeAllRanges();
      for (const range of ranges) selection.addRange(range);
    }
    active?.focus({ preventScroll: true });
  }
  return copied;
}

/** Select everything inside `element`, as if the person had dragged over it. */
export function selectContents(element: Element): boolean {
  const selection = window.getSelection();
  if (!selection) return false;
  const range = document.createRange();
  range.selectNodeContents(element);
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

/** The text a copy button belongs to: the `<code>` of the snippet (or key
 * line) the button sits in, or of the snippet right before the button's row. */
export function nearbyCode(button: Element | null | undefined): Element | null {
  const own = button?.closest(".snippet, .keyline");
  if (own) return own.querySelector("code");
  const before = button?.parentElement?.previousElementSibling;
  return before?.matches(".snippet") ? before.querySelector("code") : null;
}
