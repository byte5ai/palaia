/**
 * Temporary memories (issue 168): a memory for one task — the sources behind
 * a report, the research for a trip — kept apart from everyday memories and
 * closed when the task is done.
 *
 * - `NewTemporaryMemory` is the "New temporary memory" dialog
 *   (`POST /api/vaults` with `ephemeral: true` and an optional number of
 *   days until it is due).
 * - `TemporaryMemoryBanner` sits above a temporary memory's notes: when it
 *   is due, and the two things to do at the end of the task.
 *   - "Keep notes…" copies chosen notes into an everyday memory
 *     (`POST /api/vaults/{key}/promote`) — all or nothing; a note that
 *     already exists there is named and nothing is copied.
 *   - "Close…" takes it away from every AI app and archives its folder
 *     (`POST /api/vaults/{key}/close`). Nothing is deleted, and the name has
 *     to be typed to confirm, the same confirmation the API asks for.
 *
 * Nothing closes on its own when the due date passes; palaia only marks it
 * as overdue.
 */
import { useState } from "react";

import { Button, Dialog, LabeledInput, useToast } from "../components";
import type { NoteSummary, VaultSummary } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { shortDate } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { InfoIcon, WarningIcon } from "../shell/icons";
import { temporaryMemoryMessages } from "./TemporaryMemory.messages";

const DEFAULT_DAYS = 14;
const NAME_RE = /^[a-z0-9][a-z0-9-]{0,31}$/;

export function NewTemporaryMemory({
  open,
  onCreated,
  onCancel,
}: {
  open: boolean;
  onCreated: (key: string) => void;
  onCancel: () => void;
}) {
  const t = useMessages(temporaryMemoryMessages);
  const toast = useToast();
  const [key, setKey] = useState("");
  const [purpose, setPurpose] = useState("");
  const [days, setDays] = useState(String(DEFAULT_DAYS));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const name = key.trim();
  const nameInvalid = name !== "" && !NAME_RE.test(name);

  async function create() {
    setSaving(true);
    setError(null);
    const ttl = Number.parseInt(days, 10);
    try {
      const created = await api.createVault({
        key: name,
        purpose: purpose.trim() || undefined,
        ephemeral: true,
        ttl_days: Number.isFinite(ttl) && ttl > 0 ? ttl : undefined,
      });
      toast.show(t.created(created.key));
      setKey("");
      setPurpose("");
      setDays(String(DEFAULT_DAYS));
      onCreated(created.key);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onCancel}
      size="form"
      title={t.newTitle}
      description={t.newDescription}
      footer={
        <>
          <Button onClick={onCancel} disabled={saving}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            onClick={() => void create()}
            loading={saving}
            disabled={!name || nameInvalid}
          >
            {saving ? t.creating : t.create}
          </Button>
        </>
      }
    >
      <LabeledInput
        label={t.nameLabel}
        placeholder={t.namePlaceholder}
        hint={t.nameHint}
        error={nameInvalid ? t.nameError : undefined}
        invalid={nameInvalid}
        autoComplete="off"
        value={key}
        onChange={(event) => setKey(event.target.value)}
      />
      <LabeledInput
        label={t.purposeLabel}
        optional
        placeholder={t.purposePlaceholder}
        hint={t.purposeHint}
        value={purpose}
        onChange={(event) => setPurpose(event.target.value)}
      />
      <LabeledInput
        label={t.daysLabel}
        optional
        type="number"
        min={1}
        max={3650}
        hint={t.daysHint}
        value={days}
        onChange={(event) => setDays(event.target.value)}
      />
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

function KeepNotes({
  vault,
  notes,
  targets,
  onDone,
}: {
  vault: VaultSummary;
  notes: NoteSummary[];
  targets: VaultSummary[];
  onDone: () => void;
}) {
  const t = useMessages(temporaryMemoryMessages);
  const toast = useToast();
  const [target, setTarget] = useState(targets[0]?.key ?? "");
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggle(permalink: string) {
    setChosen((prev) => {
      const next = new Set(prev);
      if (next.has(permalink)) next.delete(permalink);
      else next.add(permalink);
      return next;
    });
  }

  async function keep() {
    setSaving(true);
    setError(null);
    try {
      const result = await api.promoteNotes(vault.key, {
        target,
        notes: notes.filter((n) => chosen.has(n.permalink)).map((n) => n.permalink),
      });
      toast.show(t.copied(result.promoted.length, result.target));
      setChosen(new Set());
      onDone();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  if (targets.length === 0) {
    return <p className="t-sm t-muted">{t.noTargets}</p>;
  }

  return (
    <div className="stack stack--3" data-testid="keep-notes">
      <label className="row row--wrap">
        <span className="t-strong">{t.copyInto}</span>
        <select
          className="vaultpick"
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          aria-label={t.copyInto}
        >
          {targets.map((v) => (
            <option key={v.key} value={v.key}>
              {v.key}
            </option>
          ))}
        </select>
      </label>
      {notes.length === 0 ? (
        <p className="t-sm t-muted">{t.noNotes}</p>
      ) : (
        <ul className="memories-keep">
          {notes.map((note) => (
            <li key={note.permalink}>
              <label className="checkrow">
                <input
                  type="checkbox"
                  checked={chosen.has(note.permalink)}
                  onChange={() => toggle(note.permalink)}
                />
                <span>{note.title}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      <p className="t-sm t-muted">{t.keepHint}</p>
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
      <div>
        <Button
          variant="primary"
          size="sm"
          onClick={() => void keep()}
          loading={saving}
          disabled={chosen.size === 0 || !target}
        >
          {saving ? t.copying : t.copyButton(chosen.size, target)}
        </Button>
      </div>
    </div>
  );
}

function CloseMemory({ vault, onClosed }: { vault: VaultSummary; onClosed: () => void }) {
  const t = useMessages(temporaryMemoryMessages);
  const toast = useToast();
  const [confirm, setConfirm] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function close() {
    setSaving(true);
    setError(null);
    try {
      const result = await api.closeVault(vault.key, confirm);
      toast.show(t.closed(result.key));
      onClosed();
    } catch (err) {
      setError(describeApiError(err));
      setSaving(false);
    }
  }

  return (
    <div className="stack stack--3" data-testid="close-memory">
      <p className="t-sm">{t.closeText(vault.key)}</p>
      <LabeledInput
        label={t.typeToConfirm(vault.key)}
        value={confirm}
        onChange={(event) => setConfirm(event.target.value)}
        autoComplete="off"
      />
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
      <div>
        <Button
          variant="danger"
          size="sm"
          onClick={() => void close()}
          loading={saving}
          disabled={confirm !== vault.key}
        >
          {saving ? t.closing : t.closeButton(vault.key)}
        </Button>
      </div>
    </div>
  );
}

export function TemporaryMemoryBanner({
  vault,
  vaults,
  notes,
  onClosed,
  onPromoted,
  now: nowProp,
}: {
  vault: VaultSummary;
  vaults: VaultSummary[];
  notes: NoteSummary[];
  onClosed: () => void;
  onPromoted: () => void;
  now?: number;
}) {
  const t = useMessages(temporaryMemoryMessages);
  const locale = useLocale();
  const [panel, setPanel] = useState<"keep" | "close" | null>(null);
  // Read once per mount: "overdue" is a day-level fact, not a ticking clock.
  const [now] = useState(() => nowProp ?? Date.now());
  const overdue = vault.expires ? Date.parse(vault.expires) < now : false;
  const targets = vaults.filter((v) => v.key !== vault.key && !v.ephemeral && v.writable);
  const Icon = overdue ? WarningIcon : InfoIcon;

  return (
    <div
      className={`callout ${overdue ? "callout--warn" : "callout--info"}`}
      data-testid="temporary-memory"
    >
      <Icon className="icon" />
      <div className="callout__main">
        <p className="callout__title">{overdue ? t.overdueTitle : t.temporaryTitle}</p>
        <p className="callout__text">
          {vault.expires
            ? overdue
              ? t.wasDue(shortDate(vault.expires, locale))
              : t.isDue(shortDate(vault.expires, locale))
            : t.noDueDate}{" "}
          {t.keepThenClose}
        </p>
        <div className="callout__actions">
          <Button
            size="sm"
            onClick={() => setPanel(panel === "keep" ? null : "keep")}
            aria-expanded={panel === "keep"}
          >
            {t.keepNotes}
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => setPanel(panel === "close" ? null : "close")}
            aria-expanded={panel === "close"}
          >
            {t.close}
          </Button>
        </div>
        {panel === "keep" ? (
          <div className="memories-temp__panel">
            <KeepNotes
              vault={vault}
              notes={notes}
              targets={targets}
              onDone={() => {
                setPanel(null);
                onPromoted();
              }}
            />
          </div>
        ) : null}
        {panel === "close" ? (
          <div className="memories-temp__panel">
            <CloseMemory vault={vault} onClosed={onClosed} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
