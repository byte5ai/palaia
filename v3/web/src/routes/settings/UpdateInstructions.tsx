import { useRef } from "react";

import { IconButton } from "../../components/Button";
import { buttonClass } from "../../components/buttonClass";
import type { UpdateGuidance } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { useCopy } from "../../lib/useCopy";
import { CopyIcon } from "../../shell/icons";
import { updatesMessages } from "./Updates.messages";

/**
 * Guidance as any hub sends it: a hub from before rc18, which an open tab
 * may ask after a rollback, sends no `windows_commands` (issue 1091).
 */
type GuidanceFromAnyHub = Omit<UpdateGuidance, "windows_commands"> &
  Partial<Pick<UpdateGuidance, "windows_commands">>;

/**
 * Where this install has no update button: the hub's plain words, the
 * command that installs the update here with a copy button, and the update
 * guide — the only action when palaia doesn't know how it was installed.
 * Several commands are steps to run one after the other, each with its own
 * copy button (issue 881): the next one only once the one before worked.
 * Where those need a Unix shell, the command Windows runs in PowerShell in
 * their place follows under its own heading.
 */
export function UpdateInstructions({ guidance }: { guidance: GuidanceFromAnyHub }) {
  const t = useMessages(updatesMessages);
  const steps = guidance.commands;
  // Where the commands need a Unix shell: what Windows runs in their place.
  const windows = guidance.windows_commands ?? [];
  return (
    <div className="stack stack--2">
      <p>{guidance.message}</p>
      {steps.length === 1 ? <CommandSnippet command={steps[0]} label={t.copyTitle} /> : null}
      {steps.length > 1 ? (
        <ol className="stack stack--2">
          {steps.map((command, index) => (
            <li key={command}>
              <CommandSnippet command={command} label={t.copyStepTitle(index + 1)} />
            </li>
          ))}
        </ol>
      ) : null}
      {windows.length > 0 ? (
        <div className="stack stack--2">
          <p>{t.windowsTitle}</p>
          {windows.map((command) => (
            <CommandSnippet key={command} command={command} label={t.copyWindowsTitle} />
          ))}
        </div>
      ) : null}
      {guidance.kind === "link" ? (
        <div>
          <a
            className={buttonClass({ variant: "primary", size: "sm" })}
            href={guidance.docs_url}
            target="_blank"
            rel="noreferrer"
          >
            {t.guideOpen}
          </a>
        </div>
      ) : (
        <p className="t-muted">
          <a href={guidance.docs_url} target="_blank" rel="noreferrer">
            {t.guideMore}
          </a>
        </p>
      )}
    </div>
  );
}

/** A command with its copy button. */
export function CommandSnippet({ command, label }: { command: string; label: string }) {
  const t = useMessages(updatesMessages);
  const copy = useCopy();
  const code = useRef<HTMLElement>(null);
  return (
    <div className="snippet snippet--wrap">
      <code ref={code}>{command}</code>
      <IconButton
        title={label}
        aria-label={label}
        onClick={() => {
          void copy(command, { copied: t.copied, failed: t.copyFailed, select: code.current });
        }}
      >
        <CopyIcon className="icon" />
      </IconButton>
    </div>
  );
}
