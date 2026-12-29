/**
 * How much of a whole is done, or how large a part is. `value` of `total`
 * fills the bar; without a `total` yet, the bar shows that something runs.
 * `flat` is the quiet version for comparing parts in a list: it carries no
 * meaning of its own, the number next to it does.
 */
export function ProgressBar({
  value,
  total,
  label,
  flat = false,
}: {
  value: number;
  total: number;
  /** What progresses, for a screen reader. Not needed for `flat`. */
  label?: string;
  flat?: boolean;
}) {
  const share = total > 0 ? Math.min(100, (value / total) * 100) : 0;
  const className = [
    "progressbar",
    flat ? "progressbar--flat" : "",
    total > 0 ? "" : "progressbar--waiting",
  ]
    .filter(Boolean)
    .join(" ");
  if (flat) {
    return (
      <span className={className} aria-hidden="true">
        <span className="progressbar__fill" style={{ width: `${share}%` }} />
      </span>
    );
  }
  return (
    <div
      className={className}
      role="progressbar"
      aria-label={label}
      aria-valuemin={total > 0 ? 0 : undefined}
      aria-valuemax={total > 0 ? total : undefined}
      aria-valuenow={total > 0 ? Math.min(value, total) : undefined}
    >
      <span className="progressbar__fill" style={total > 0 ? { width: `${share}%` } : undefined} />
    </div>
  );
}
