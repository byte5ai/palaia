import { type ReactNode, useEffect, useId, useRef } from "react";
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

/**
 * A modal for one task: create something, or confirm something.
 *
 * Title and a close button on top, the form or message, then Cancel and one
 * primary action. Escape and the scrim close it; focus moves into it on open,
 * stays inside while it is open, and returns to whatever opened it. Below
 * 768 px it is a bottom sheet.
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
}) {
  const t = useMessages(dialogMessages);
  const titleId = useId();
  const descId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    // First field if there is one, otherwise the first control.
    const first =
      panel?.querySelector<HTMLElement>("input, select, textarea") ??
      panel?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? panel)?.focus();

    const self = Symbol("dialog");
    openDialogs.push(self);

    function onKeyDown(event: KeyboardEvent) {
      if (openDialogs[openDialogs.length - 1] !== self) return;
      if (event.key === "Escape") {
        event.stopPropagation();
        onCloseRef.current();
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
    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      openDialogs.splice(openDialogs.indexOf(self), 1);
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [open]);

  if (!open) return null;

  return createPortal(
    <div
      className={size === "side" ? "scrim scrim--side" : "scrim"}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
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
