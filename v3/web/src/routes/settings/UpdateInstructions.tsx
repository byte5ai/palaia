import { useRef } from "react";

import { Button } from "../../components/Button";
import { buttonClass } from "../../components/buttonClass";
import type { UpdateGuidance } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { useCopy } from "../../lib/useCopy";
import { CopyIcon } from "../../shell/icons";
import { updatesMessages } from "./Updates.messages";

/**
 * Where this install has no update button: the hub's plain words, the one
 * command that installs the update here with a copy button, and the update
 * guide — the only action when palaia doesn't know how it was installed.
 */
export function UpdateInstructions({ guidance }: { guidance: UpdateGuidance }) {
  const t = useMessages(updatesMessages);
  const copy = useCopy();
  const code = useRef<HTMLElement>(null);
  const command = guidance.commands.join("\n");
  return (
    <div className="stack stack--2">
      <p>{guidance.message}</p>
      {command ? (
        <div className="snippet snippet--wrap">
          <code ref={code}>{command}</code>
          <Button
            size="sm"
            title={t.copyTitle}
            aria-label={t.copyTitle}
            onClick={() => {
              void copy(command, { copied: t.copied, failed: t.copyFailed, select: code.current });
            }}
          >
            <CopyIcon className="icon--sm" />
            {t.copy}
          </Button>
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
