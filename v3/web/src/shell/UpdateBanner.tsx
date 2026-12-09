import { useEffect, useState } from "react";

import { Button, LinkButton } from "../components/Button";
import { Callout } from "../components/Callout";
import { useToast } from "../components/Toast";
import type { UpdateCheckResponse } from "../lib/api/client";
import { api } from "../lib/api/client";
import { copyAndTell } from "../lib/useCopy";
import { CopyIcon } from "./icons";

const DISMISSED_KEY = "palaia.update.dismissed_version";

function readDismissedVersion(): string | null {
  try {
    return window.localStorage.getItem(DISMISSED_KEY);
  } catch {
    // Private browsing / blocked site data: the banner just reappears
    // every visit instead of remembering a dismissal — no worse than not
    // having one.
    return null;
  }
}

function writeDismissedVersion(version: string): void {
  try {
    window.localStorage.setItem(DISMISSED_KEY, version);
  } catch {
    // Same as above — dismissing this once, this visit, is still fine.
  }
}

/**
 * SPEC-501 deliverable #4: the "Update available" banner. Renders nothing
 * until `GET /api/update/check` actually reports `update_available` — "up
 * to date" and "could not check" are both quiet states (this SPEC's own
 * non-goal: no nagging, no error page for an offline hub). Never performs
 * an update itself: it links to Settings › Updates, which has the "Update
 * now" button where this install has a host updater (SPEC-501 amendment
 * 2026-12-09), and otherwise shows how to update by hand — see
 * `palaia_hub.update.update_guidance`.
 */
export function UpdateBanner() {
  const toast = useToast();
  const [check, setCheck] = useState<UpdateCheckResponse | null>(null);
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(() =>
    readDismissedVersion(),
  );

  useEffect(() => {
    let cancelled = false;
    api
      .updateCheck()
      .then((result) => {
        if (!cancelled) setCheck(result);
      })
      .catch(() => {
        // Same rule as the hub's own /api/update/check: a failure here is
        // silence, never an error banner.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!check || check.state !== "update_available") return null;
  if (check.latest_version && check.latest_version === dismissedVersion) return null;

  const { guidance } = check;
  // With a host updater the update is one click on the Updates page; the
  // hand-made commands would only be a detour.
  const commands = check.updater_present ? [] : guidance.commands;
  const message = check.updater_present
    ? "You can install it in Settings › Updates."
    : guidance.message;

  return (
    <div className="update-banner">
      <Callout
        tone="info"
        role="status"
        title="Update available"
        actions={
          <>
            <LinkButton size="sm" variant="primary" to="/settings/updates">
              {check.updater_present ? "Update now" : "Open Updates"}
            </LinkButton>
            {commands.map((command) => (
              <Button
                key={command}
                size="sm"
                onClick={(event) => {
                  void copyAndTell(toast, command, {
                    copied: "Command copied.",
                    failed: "Couldn't copy. Select the command and copy it.",
                    select: event.currentTarget.querySelector(".t-mono"),
                  });
                }}
                title="Copy this command"
              >
                <CopyIcon className="icon--sm" />
                <span className="t-mono">{command}</span>
              </Button>
            ))}
            <Button
              variant="plain"
              size="sm"
              onClick={() => {
                if (check.latest_version) {
                  writeDismissedVersion(check.latest_version);
                  setDismissedVersion(check.latest_version);
                }
              }}
            >
              Dismiss
            </Button>
          </>
        }
      >
        <p>
          palaia {check.current_version}
          {check.latest_version ? ` → ${check.latest_version}` : ""}
          {check.latest_tag === "beta" ? " (a test version)" : ""}. {message}
        </p>
      </Callout>
    </div>
  );
}
