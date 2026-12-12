/**
 * The state a screen shows when its feature needs dashboard sign-in and
 * nobody is signed in (SPEC-705 "Safety"; the same pattern as SPEC-604's
 * backup download): why, and the one control that fixes it — turn sign-in
 * on, or create the owner account first; once saved, the restart that
 * applies it.
 *
 * The hub answers these features' routes with 403 in Locked mode without
 * dashboard sign-in and while no owner account exists. A signed-out owner
 * on a hub *with* sign-in gets 401 instead, which the API client already
 * turns into the sign-in page.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import type { ModeStatus, SetupStatus } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useMessages } from "../lib/i18n";
import { Button } from "./Button";
import { Callout } from "./Callout";
import { RestartCallout } from "./RestartHub";
import { signInRequiredMessages } from "./SignInRequired.messages";

export function SignInRequired({
  title,
  reason,
  testId = "needs-sign-in",
}: {
  /** What needs sign-in, e.g. "Credentials need dashboard sign-in". */
  title: string;
  /** Why, in one or two sentences. */
  reason: string;
  testId?: string;
}) {
  const t = useMessages(signInRequiredMessages);
  const [mode, setMode] = useState<ModeStatus | null>(null);
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  const [owner, setOwner] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .mode()
      .then((value) => !cancelled && setMode(value))
      .catch(() => {});
    api
      .setupStatus()
      .then((value) => !cancelled && setSetup(value))
      .catch(() => {});
    api
      .ownerAccount()
      .then((value) => !cancelled && setOwner(value.configured))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Saved but not yet running: the restart is the one step left.
  const pendingRestart =
    !!mode &&
    mode.restart_required &&
    mode.oauth_enabled &&
    (mode.configured_mode !== "locked" || mode.dashboard_require_sign_in === true);

  async function turnOn() {
    if (!mode) return;
    setBusy(true);
    setError(null);
    try {
      const body: Parameters<typeof api.changeMode>[0] = { dashboard_require_sign_in: true };
      if (!mode.oauth_enabled) {
        body.oauth_enabled = true;
        body.oauth_issuer = mode.oauth_issuer ?? window.location.origin;
      }
      setMode(await api.changeMode(body));
      api
        .setupStatus()
        .then(setSetup)
        .catch(() => {});
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  }

  if (pendingRestart) {
    return (
      <div data-testid={testId}>
        <RestartCallout supported={setup?.restart_supported ?? false}>
          <p>{t.afterRestart}</p>
        </RestartCallout>
      </div>
    );
  }

  return (
    <div data-testid={testId}>
      <Callout
        tone="warn"
        title={title}
        actions={
          owner === false ? (
            <Link className="btn btn--primary" to="/onboarding?step=account">
              {t.createOwner}
            </Link>
          ) : (
            <Button variant="primary" loading={busy} disabled={!mode} onClick={() => void turnOn()}>
              {busy ? t.turningOn : t.turnOn}
            </Button>
          )
        }
      >
        <p>
          {reason} {owner === false ? t.needsOwner : t.restartsOnce}
        </p>
        {error ? (
          <p className="field__error" role="alert">
            {error}
          </p>
        ) : null}
      </Callout>
    </div>
  );
}
