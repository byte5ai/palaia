/**
 * Signing in to an outside server (SPEC-706) from the Add-ons page.
 *
 * The owner picks the access to allow (preselected: what the server asks
 * for), opens the service's own sign-in page, and comes back signed in.
 * When the dashboard has an HTTPS address, that tab returns to palaia by
 * itself (`/add-ons?signed_in=<key>`); otherwise the service sends the
 * browser to a loopback address where nothing listens, and the owner
 * pastes that address here. The hub completes either way and checks it;
 * no token ever reaches this page.
 */
import { useCallback, useEffect, useState } from "react";

import {
  Button,
  Callout,
  ConfirmDialog,
  Dialog,
  Disclosure,
  Field,
  IconButton,
  Input,
  LabeledInput,
  StatusPill,
  useToast,
} from "../components";
import { buttonClass } from "../components/buttonClass";
import type {
  UpstreamSignInOptions,
  UpstreamSignInSeen,
  UpstreamSignInStart,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useMessages } from "../lib/i18n";
import { TrashIcon } from "../shell/icons";
import { addonSignInMessages } from "./AddonSignIn.messages";
import { type SignInTarget } from "./addonSignInState";

/** The sign-in state pill and the Sign in / Sign out buttons of one row. */
export function SignInControls({
  target,
  onSignIn,
  onChanged,
}: {
  target: SignInTarget;
  onSignIn: (target: SignInTarget) => void;
  onChanged: () => void;
}) {
  const t = useMessages(addonSignInMessages);
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const signIn = target.signIn;
  if (!signIn) return null;

  async function signOut() {
    setBusy(true);
    try {
      await api.signOutOfUpstream(target.upstreamKey);
      toast.show(t.signedOutToast(target.name));
      setConfirming(false);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {signIn.state === "signed_in" ? null : (
        <>
          <StatusPill tone="warn" title={signIn.detail}>
            {signIn.state === "step_up_needed" ? t.moreAccess : t.signInNeeded}
          </StatusPill>
          <Button size="sm" variant="primary" onClick={() => onSignIn(target)}>
            {t.signIn}
          </Button>
        </>
      )}
      {/* A server that asks for more access still holds a sign-in: the
          owner can end it without first granting what it asks for. */}
      {signIn.state === "signed_in" || signIn.state === "step_up_needed" ? (
        <Button size="sm" onClick={() => setConfirming(true)} disabled={busy}>
          {t.signOut}
        </Button>
      ) : null}
      <ConfirmDialog
        open={confirming}
        onCancel={() => setConfirming(false)}
        onConfirm={() => void signOut()}
        title={t.signOutTitle(target.name)}
        confirmLabel={t.signOut}
        destructive
        busy={busy}
      >
        <p>{t.signOutText}</p>
      </ConfirmDialog>
    </>
  );
}

/** Scope names typed by hand: split on whitespace, no empties. */
function typedScopes(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

/** The server now signs in elsewhere than the owner was shown (SPEC-706):
 * the hub stored and sent nothing. */
function changedSinceShown(err: unknown): boolean {
  return err instanceof ApiError && err.status === 409;
}

function ClientForm({
  upstreamKey,
  seen,
  onSaved,
  onChanged,
}: {
  upstreamKey: string;
  seen: UpstreamSignInSeen;
  onSaved: () => void;
  /** The dialog shows `message` with where the server signs in now. */
  onChanged: (message: string) => void;
}) {
  const t = useMessages(addonSignInMessages);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await api.setUpstreamSignInClient(upstreamKey, clientId.trim(), clientSecret || null, seen);
      setClientSecret("");
      onSaved();
    } catch (err) {
      if (changedSinceShown(err)) onChanged(describeApiError(err));
      else setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stack stack--2">
      <LabeledInput
        label={t.clientId}
        value={clientId}
        autoComplete="off"
        onChange={(event) => setClientId(event.target.value)}
      />
      <LabeledInput
        label={t.clientSecret}
        hint={t.clientSecretHint}
        optional
        type="password"
        autoComplete="new-password"
        value={clientSecret}
        onChange={(event) => setClientSecret(event.target.value)}
      />
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
      <div>
        <Button
          size="sm"
          onClick={() => void save()}
          loading={saving}
          disabled={clientId.trim() === ""}
        >
          {saving ? t.savingClient : t.saveClient}
        </Button>
      </div>
    </div>
  );
}

export function SignInDialog({
  target,
  loaded = null,
  onClose,
  onSignedIn,
}: {
  target: SignInTarget;
  /** The server's sign-in options, when they were asked for already. */
  loaded?: UpstreamSignInOptions | null;
  onClose: () => void;
  onSignedIn: () => void;
}) {
  const t = useMessages(addonSignInMessages);
  const toast = useToast();
  const key = target.upstreamKey;
  const name = target.name;
  const [options, setOptions] = useState<UpstreamSignInOptions | null>(loaded);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set(loaded?.default_scopes));
  const [extra, setExtra] = useState("");
  const [started, setStarted] = useState<UpstreamSignInStart | null>(null);
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState<"start" | "finish" | "check" | "client" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fetchOptions = useCallback(
    () =>
      api
        .getUpstreamSignInOptions(key)
        .then((next) => {
          setOptions(next);
          setChosen(new Set(next.default_scopes));
        })
        .catch((err: unknown) => setLoadError(describeApiError(err))),
    [key],
  );

  useEffect(() => {
    if (!loaded) void fetchOptions();
  }, [loaded, fetchOptions]);

  /** Ask again after the client changed: the way to sign in may differ. */
  function load() {
    setOptions(null);
    setLoadError(null);
    void fetchOptions();
  }

  const done = useCallback(() => {
    toast.show(t.signedInToast(name));
    onSignedIn();
  }, [toast, t, name, onSignedIn]);

  const check = useCallback(
    async (quiet: boolean) => {
      if (!quiet) setBusy("check");
      try {
        const state = await api.getUpstreamSignIn(key);
        if (state.state === "signed_in") done();
        else if (!quiet) setError(t.notYet);
      } catch (err) {
        if (!quiet) setError(describeApiError(err));
      } finally {
        if (!quiet) setBusy(null);
      }
    },
    [key, done, t.notYet],
  );

  // The service's page returned to palaia in another tab: coming back to
  // this one is the moment to look.
  useEffect(() => {
    if (!started || started.paste_address) return;
    const onFocus = () => void check(true);
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [started, check]);

  const offered = options
    ? [...new Set([...options.default_scopes, ...options.offered_scopes])]
    : [];

  function toggle(scope: string, on: boolean) {
    setChosen((prev) => {
      const next = new Set(prev);
      if (on) next.add(scope);
      else next.delete(scope);
      return next;
    });
  }

  /** Show where the server signs in now; the owner confirms that one or not. */
  function changed(message: string) {
    setError(message);
    void fetchOptions();
  }

  const seen: UpstreamSignInSeen | null = options
    ? { issuer: options.issuer, resource: options.resource }
    : null;

  async function start() {
    if (!seen) return;
    setBusy("start");
    setError(null);
    try {
      const scopes = [...new Set([...offered.filter((s) => chosen.has(s)), ...typedScopes(extra)])];
      setStarted(await api.startUpstreamSignIn(key, scopes, seen));
    } catch (err) {
      setError(describeApiError(err));
      if (changedSinceShown(err)) void fetchOptions();
    } finally {
      setBusy(null);
    }
  }

  async function finish() {
    setBusy("finish");
    setError(null);
    try {
      await api.completeUpstreamSignIn(key, address.trim());
      done();
    } catch (err) {
      setError(describeApiError(err));
      // The hub burns a flow whose answer it refused: start again.
      setStarted(null);
      setAddress("");
    } finally {
      setBusy(null);
    }
  }

  async function forgetClient() {
    setBusy("client");
    try {
      await api.removeUpstreamSignInClient(key);
      load();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  const needsClient = options?.registration === "needs-client";
  const stepUp = target.signIn?.step_up_scopes ?? [];

  let footer = (
    <>
      <Button onClick={onClose}>{t.cancel}</Button>
      {options && !needsClient && !started ? (
        <Button variant="primary" onClick={() => void start()} loading={busy === "start"}>
          {busy === "start" ? t.starting : t.start}
        </Button>
      ) : null}
    </>
  );
  if (started) {
    footer = (
      <>
        <Button onClick={onClose}>{t.cancel}</Button>
        {started.paste_address ? (
          <Button
            variant="primary"
            onClick={() => void finish()}
            loading={busy === "finish"}
            disabled={address.trim() === ""}
          >
            {busy === "finish" ? t.finishing : t.finish}
          </Button>
        ) : (
          <Button variant="primary" onClick={() => void check(false)} loading={busy === "check"}>
            {busy === "check" ? t.checking : t.check}
          </Button>
        )}
      </>
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.title(target.name)}
      description={t.description}
      size="form"
      footer={footer}
    >
      <div className="stack stack--3" data-testid="sign-in-dialog">
        {loadError ? (
          <p className="field__error" role="alert">
            {t.cannotStart(loadError)}
          </p>
        ) : !options ? (
          <p className="t-muted">{t.loading}</p>
        ) : (
          <>
            <Callout tone="warn" title={t.actsAsYouTitle}>
              {t.actsAsYou}
            </Callout>
            {stepUp.length > 0 ? (
              <Callout tone="info" title={t.moreAccess}>
                {t.stepUp(stepUp.join(" "))}
              </Callout>
            ) : null}
            <p className="t-sm">
              {t.signsInAt} <code>{options.issuer}</code>
            </p>

            {needsClient ? (
              <Callout tone="info" title={t.clientTitle}>
                <div className="stack stack--2">
                  <p>
                    {t.clientText} <code data-testid="redirect-uri">{options.redirect_uri}</code>
                  </p>
                  <ClientForm
                    upstreamKey={key}
                    seen={{ issuer: options.issuer, resource: options.resource }}
                    onSaved={load}
                    onChanged={changed}
                  />
                </div>
              </Callout>
            ) : started ? (
              <div className="stack stack--2">
                {started.paste_address ? (
                  <ol className="stack stack--1">
                    {t.pasteSteps.map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ol>
                ) : (
                  <p>{t.returnSteps}</p>
                )}
                <div>
                  <a
                    className={buttonClass({ variant: "primary", size: "sm" })}
                    href={started.authorization_url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {t.openPage}
                  </a>
                </div>
                {started.paste_address ? (
                  <Field label={t.pasteLabel}>
                    <Input
                      value={address}
                      autoComplete="off"
                      spellCheck={false}
                      onChange={(event) => setAddress(event.target.value)}
                    />
                  </Field>
                ) : null}
              </div>
            ) : (
              <>
                <div className="stack stack--2">
                  <span className="field__label">{t.accessLabel}</span>
                  {offered.length === 0 ? (
                    <p className="t-sm t-muted">{t.noAccessListed}</p>
                  ) : (
                    <>
                      {offered.map((scope) => (
                        <label key={scope} className="checkrow">
                          <input
                            type="checkbox"
                            checked={chosen.has(scope)}
                            onChange={(event) => toggle(scope, event.target.checked)}
                          />
                          <code>{scope}</code>
                        </label>
                      ))}
                      <span className="field__hint">{t.accessHint}</span>
                    </>
                  )}
                </div>
                <LabeledInput
                  label={t.extraAccess}
                  hint={t.extraAccessHint}
                  optional
                  value={extra}
                  autoComplete="off"
                  spellCheck={false}
                  onChange={(event) => setExtra(event.target.value)}
                />
                {options.registration === "pre-registered" ? (
                  <p className="t-sm t-muted">
                    {t.usesOwnClient}{" "}
                    <IconButton
                      title={t.removeClient}
                      className="iconbtn--danger"
                      onClick={() => void forgetClient()}
                      disabled={busy === "client"}
                    >
                      <TrashIcon className="icon" />
                    </IconButton>
                  </p>
                ) : (
                  <Disclosure summary={t.ownClient}>
                    <div className="stack stack--2">
                      <p className="t-sm">
                        {t.ownClientText} <code>{options.redirect_uri}</code>
                      </p>
                      <ClientForm
                        upstreamKey={key}
                        seen={{ issuer: options.issuer, resource: options.resource }}
                        onSaved={load}
                        onChanged={changed}
                      />
                    </div>
                  </Disclosure>
                )}
              </>
            )}
            {error ? (
              <p className="field__error" role="alert">
                {error}
              </p>
            ) : null}
          </>
        )}
      </div>
    </Dialog>
  );
}
