import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { useMessages } from "../lib/i18n";
import { CloseIcon } from "../shell/icons";
import { Button, IconButton } from "./Button";
import { dialogMessages } from "./Dialog.messages";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Open dialogs, the topmost last: a confirm opened from a side panel is the
 * one that Escape closes and that keeps the focus. */
const openDialogs: symbol[] = [];
/** The page's own scrolling, given back when the last dialog closes. */
let pageOverflow = "";

type FormField = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const FORM_FIELD = "input, select, textarea";

function fieldValue(field: FormField): string | boolean {
  return field instanceof HTMLInputElement && (field.type === "checkbox" || field.type === "radio")
    ? field.checked
    : field.value;
}

/** What the person entered into the fields of one open dialog, read from the
 * fields themselves so that no form has to report it. */
class Entries {
  private before = new Map<EventTarget, string | boolean>();
  private touched = new Set<FormField>();

  /** The value a field has before the person changes it. */
  focused(target: EventTarget | null) {
    if (target instanceof HTMLElement && target.matches(FORM_FIELD) && !this.before.has(target))
      this.before.set(target, fieldValue(target as FormField));
  }

  changed(target: EventTarget | null) {
    if (target instanceof HTMLElement && target.matches(FORM_FIELD))
      this.touched.add(target as FormField);
  }

  /** Whether closing `panel` would lose something. A changed field that the
   * form has hidden since still counts, except where no field is left: then
   * the form was sent and the dialog shows its result. */
  wouldBeLost(panel: HTMLElement | null): boolean {
    if (!panel?.querySelector(FORM_FIELD)) return false;
    return [...this.touched].some(
      (field) => !panel.contains(field) || fieldValue(field) !== this.before.get(field),
    );
  }
}

/**
 * A modal for one task: create something, or confirm something.
 *
 * Title and a close button on top, the form or message, then Cancel and one
 * primary action. Escape and the scrim close it, and ask first once something
 * was entered (issue 1374), because both happen by accident. Focus moves into
 * it on open, stays inside while it is open, and returns to whatever opened
 * it. Below 768 px it is a bottom sheet.
 *
 * `size="side"` is the same modal as a panel on the right edge, for the
 * details of one row of a table: the table stays visible behind it.
 */
export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "default",
  holdsEntries = true,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** Usually Cancel + one primary button. */
  footer?: ReactNode;
  /** `form` is a little wider, for dialogs with several fields; `side` is a
   * full-height panel on the right. */
  size?: "default" | "form" | "side";
  /** `false` for a panel whose fields are only choices for its buttons (which
   * tool set to download for): nothing to save, so it closes without asking. */
  holdsEntries?: boolean;
}) {
  const t = useMessages(dialogMessages);
  const titleId = useId();
  const descId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const entries = useRef<Entries | null>(null);
  const [asking, setAsking] = useState(false);

  /** Escape or a click beside the dialog. */
  function dismiss() {
    if (holdsEntries && entries.current?.wouldBeLost(panelRef.current)) setAsking(true);
    else onClose();
  }
  const dismissRef = useRef(dismiss);
  useEffect(() => {
    dismissRef.current = dismiss;
  });

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    const entered = new Entries();
    entries.current = entered;
    const onFocusIn = (event: Event) => entered.focused(event.target);
    const onEntry = (event: Event) => entered.changed(event.target);
    panel?.addEventListener("focusin", onFocusIn);
    panel?.addEventListener("input", onEntry);
    panel?.addEventListener("change", onEntry);
    // First field if there is one, otherwise the first control.
    const first =
      panel?.querySelector<HTMLElement>("input, select, textarea") ??
      panel?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? panel)?.focus();

    const self = Symbol("dialog");
    if (openDialogs.length === 0) pageOverflow = document.body.style.overflow;
    openDialogs.push(self);

    function onKeyDown(event: KeyboardEvent) {
      if (openDialogs[openDialogs.length - 1] !== self) return;
      if (event.key === "Escape") {
        event.stopPropagation();
        dismissRef.current();
        return;
      }
      if (event.key !== "Tab" || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const firstItem = items[0];
      const lastItem = items[items.length - 1];
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    document.body.style.overflow = "hidden";
    return () => {
      panel?.removeEventListener("focusin", onFocusIn);
      panel?.removeEventListener("input", onEntry);
      panel?.removeEventListener("change", onEntry);
      setAsking(false);
      document.removeEventListener("keydown", onKeyDown);
      openDialogs.splice(openDialogs.indexOf(self), 1);
      if (openDialogs.length === 0) document.body.style.overflow = pageOverflow;
      previous?.focus?.();
    };
  }, [open]);

  if (!open) return null;

  return createPortal(
    <div
      className={size === "side" ? "scrim scrim--side" : "scrim"}
      onMouseDown={(event) => {
        if (event.target !== event.currentTarget) return;
        // Keeps the browser from moving the focus out of the dialogs.
        event.preventDefault();
        dismiss();
      }}
    >
      <div
        ref={panelRef}
        className={["dialog", size === "default" ? "" : `dialog--${size}`].filter(Boolean).join(" ")}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
      >
        <div className="dialog__head">
          <div>
            <h2 className="dialog__title" id={titleId}>
              {title}
            </h2>
            {description ? (
              <p className="dialog__desc" id={descId}>
                {description}
              </p>
            ) : null}
          </div>
          <IconButton title={t.close} onClick={onClose}>
            <CloseIcon className="icon--sm" />
          </IconButton>
        </div>
        {children ? <div className="dialog__body">{children}</div> : null}
        {footer ? <div className="dialog__foot">{footer}</div> : null}
      </div>
      {asking ? (
        <Dialog
          open
          onClose={() => setAsking(false)}
          title={t.discardTitle}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>{t.keepEditing}</Button>
              <Button
                variant="danger"
                onClick={() => {
                  setAsking(false);
                  onClose();
                }}
              >
                {t.discard}
              </Button>
            </>
          }
        >
          <p>{t.discardText}</p>
        </Dialog>
      ) : null}
    </div>,
    document.body,
  );
}

/**
 * "Are you sure?" with the consequence spelled out. The confirm button
 * names the action ("Revoke access"), never just "OK"; a destructive
 * confirm is the one place a filled red button appears.
 */
export function ConfirmDialog({
  open,
  onCancel,
  onConfirm,
  title,
  children,
  confirmLabel,
  destructive = false,
  busy = false,
  confirmDisabled = false,
}: {
  open: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  title: ReactNode;
  children?: ReactNode;
  confirmLabel: string;
  destructive?: boolean;
  busy?: boolean;
  /** The dialog explains why it cannot be confirmed (e.g. the update needs a reinstall). */
  confirmDisabled?: boolean;
}) {
  const t = useMessages(dialogMessages);
  return (
    <Dialog
      open={open}
      onClose={onCancel}
      title={title}
      footer={
        <>
          <Button onClick={onCancel}>{t.cancel}</Button>
          <Button
            variant={destructive ? "danger" : "primary"}
            onClick={onConfirm}
            loading={busy}
            disabled={confirmDisabled}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children}
    </Dialog>
  );
}
