import { useState } from "react";

import { Button, Dialog, LabeledInput, useToast } from "../../components";
import { api, type VaultSummary } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { notesMessages } from "./notes.messages";

/** A note to act on: `ref` is its path or, when only one carries it, its
 * permalink. */
export interface ChosenNote {
  ref: string;
  title: string;
}

/** Runs the one action of a dialog: busy while it runs, its error in words. */
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(describeApiError(err));
      setBusy(false);
    }
  }
  const problem = error ? (
    <p className="field__error" role="alert">
      {error}
    </p>
  ) : null;
  return { busy, run, problem };
}

export function DeleteNotesDialog({
  vaultKey,
  notes,
  onClose,
  onDone,
}: {
  vaultKey: string;
  notes: ChosenNote[];
  onClose: () => void;
  /** With the `ref` of each note that is gone now. */
  onDone: (gone: ReadonlySet<string>) => void;
}) {
  const t = useMessages(notesMessages);
  const locale = useLocale();
  const toast = useToast();
  const { busy, run, problem } = useAction();
  return (
    <Dialog
      open
      onClose={onClose}
      title={notes.length === 1 ? t.deleteOne(notes[0].title) : t.deleteMany(notes.length, locale)}
      description={t.deleteText(notes.length)}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            {t.cancel}
          </Button>
          <Button
            variant="danger"
            loading={busy}
            onClick={() =>
              void run(async () => {
                const { deleted, not_deleted: left } = await api.deleteNotes(
                  vaultKey,
                  notes.map((note) => note.ref),
                );
                toast.show(
                  left.length > 0
                    ? t.deletedSome(deleted, left.length, locale)
                    : t.deleted(deleted, locale),
                  { durationMs: left.length > 0 ? 10000 : undefined },
                );
                onDone(new Set(notes.map((note) => note.ref).filter((ref) => !left.includes(ref))));
              })
            }
          >
            {t.delete}
          </Button>
        </>
      }
    >
      {problem}
    </Dialog>
  );
}

export function MoveNotesDialog({
  vaultKey,
  notes,
  folders,
  onClose,
  onDone,
}: {
  vaultKey: string;
  notes: ChosenNote[];
  /** The folders there are, offered while typing. */
  folders: string[];
  onClose: () => void;
  onDone: () => void;
}) {
  const t = useMessages(notesMessages);
  const locale = useLocale();
  const toast = useToast();
  const { busy, run, problem } = useAction();
  const [folder, setFolder] = useState("");
  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={notes.length === 1 ? t.moveOne(notes[0].title) : t.moveMany(notes.length, locale)}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            loading={busy}
            onClick={() =>
              void run(async () => {
                const result = await api.moveNotes(
                  vaultKey,
                  notes.map((note) => note.ref),
                  folder.trim(),
                );
                toast.show(
                  result.not_moved.length > 0
                    ? t.movedSome(result.moved, result.not_moved.length, locale)
                    : t.moved(result.moved, locale),
                  { durationMs: result.not_moved.length > 0 ? 10000 : undefined },
                );
                onDone();
              })
            }
          >
            {t.move}
          </Button>
        </>
      }
    >
      <LabeledInput
        label={t.targetFolder}
        hint={t.targetHint}
        value={folder}
        list="note-folders"
        autoComplete="off"
        onChange={(event) => setFolder(event.target.value)}
      />
      <datalist id="note-folders">
        {folders.map((path) => (
          <option key={path} value={path} />
        ))}
      </datalist>
      {problem}
    </Dialog>
  );
}

/** Deletes a memory with everything in it and starts it anew. */
export function ResetMemoryDialog({
  vault,
  onClose,
  onDone,
}: {
  vault: VaultSummary;
  onClose: () => void;
  onDone: () => void;
}) {
  const t = useMessages(notesMessages);
  const toast = useToast();
  const { busy, run, problem } = useAction();
  const [confirm, setConfirm] = useState("");
  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={t.resetTitle(vault.key)}
      description={t.resetText}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            {t.cancel}
          </Button>
          <Button
            variant="danger"
            loading={busy}
            disabled={confirm !== vault.key}
            onClick={() =>
              void run(async () => {
                await api.resetVault(vault.key, confirm);
                toast.show(t.resetDone(vault.key));
                onDone();
              })
            }
          >
            {t.reset}
          </Button>
        </>
      }
    >
      <p>{t.resetKeeps}</p>
      <LabeledInput
        label={t.resetConfirm(vault.key)}
        value={confirm}
        autoComplete="off"
        onChange={(event) => setConfirm(event.target.value)}
      />
      {problem}
    </Dialog>
  );
}
