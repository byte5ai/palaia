import type { ReactNode } from "react";

import { CloseIcon, ErrorIcon, InfoIcon, ReviewIcon, WarningIcon } from "../shell/icons";
import { IconButton } from "./Button";
import type { StatusTone } from "./StatusPill";

const ICON: Record<StatusTone, (props: { className?: string }) => ReactNode> = {
  ok: ReviewIcon,
  warn: WarningIcon,
  error: ErrorIcon,
  info: InfoIcon,
  neutral: InfoIcon,
};

/**
 * One tinted box for a state worth stopping at: a blocked action, a
 * restart that is due, an error. A one-sentence title, at most one more
 * sentence, and — when the dashboard can fix it — the button that does. A
 * notice the person can put away has an X in its corner.
 */
export function Callout({
  tone = "info",
  title,
  children,
  actions,
  dismiss,
  role,
}: {
  tone?: StatusTone;
  title: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
  /** Puts the notice away; `label` is the tooltip and accessible name of the X. */
  dismiss?: { label: string; onClick: () => void };
  /** "alert" for an error the person just caused; "status" for a
   * state that changed by itself. Leave unset for a standing state. */
  role?: "alert" | "status";
}) {
  const Icon = ICON[tone];
  return (
    <div className={`callout callout--${tone}`} role={role}>
      <Icon className="icon" />
      <div className="callout__main">
        <p className="callout__title">{title}</p>
        {children ? <div className="callout__text">{children}</div> : null}
        {actions ? <div className="callout__actions">{actions}</div> : null}
      </div>
      {dismiss ? (
        <IconButton title={dismiss.label} onClick={dismiss.onClick}>
          <CloseIcon className="icon" />
        </IconButton>
      ) : null}
    </div>
  );
}
