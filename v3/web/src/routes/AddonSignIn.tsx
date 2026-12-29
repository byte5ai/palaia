/**
 * Signing in to an outside server (SPEC-706) from the Add-ons page and the
 * memory import.
 *
 * One click opens the service's own sign-in page in a new tab, asking for the
 * access the server names; less, more or an own client is under "Advanced".
 * When the dashboard is open over HTTPS or the hub has a public address,
 * that tab comes back to palaia and this dialog notices by itself.
 * Otherwise the service sends the browser to a loopback address where
 * nothing listens, and the owner pastes that address here. The hub
 * completes the sign-in and checks it; no token ever reaches this page.
 */
import { useCallback, useEffect, useRef, useState } from "react";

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
import { openServiceTab, type ServiceTab } from "../lib/serviceTab";
import { TrashIcon } from "../shell/icons";
import { addonSignInMessages } from "./AddonSignIn.messages";
import { type SignInTarget } from "./addonSignInState";

/** How often the dialog asks whether the browser came back. */
const RETURN_POLL_MS = 2000;

/** The sign-in state pill and the Sign in / Sign out buttons of one row. */
/** The state of a sign-in the service still waits for; nothing when it is fine. */
export function SignInState({ signIn }: { signIn: SignInTarget["signIn"] }) {
  const t = useMessages(addonSignInMessages);
  if (!signIn || signIn.state === "signed_in") return null;
  return (
    <StatusPill tone="warn" title={signIn.detail}>
      {signIn.state === "step_up_needed" ? t.moreAccess : t.signInNeeded}
    </StatusPill>
  );
}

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
        <Button size="sm" variant="primary" onClick={() => onSignIn(target)}>
          {t.signIn}
        </Button>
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
  intro,
  upstreamKey,
  options,
  onSaved,
  onChanged,
}: {
  /** What to do with the return address shown after it. */
  intro: string;
  upstreamKey: string;
  options: UpstreamSignInOptions;
  onSaved: () => void;
  /** The dialog shows `message` with where the server signs in now. */
  onChanged: (message: string) => void;
}) {
  const t = useMessages(addonSignInMessages);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  // Some services take no address on the internet, or none of a private network.
  const [paste, setPaste] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const seen: UpstreamSignInSeen = { issuer: options.issuer, resource: options.resource };
      const id = clientId.trim();
      await api.setUpstreamSignInClient(upstreamKey, id, clientSecret || null, seen, paste);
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
      <p className="t-sm">
        {intro}{" "}
        <code data-testid="redirect-uri">
          {paste ? options.paste_redirect_uri : options.redirect_uri}
        </code>
      </p>
      {options.redirect_uri === options.paste_redirect_uri ? null : (
        <label className="checkrow">
          <input
            type="checkbox"
            checked={paste}
            onChange={(event) => setPaste(event.target.checked)}
          />
          {t.addressRefused}
        </label>
      )}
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
  shared = true,
  autoStart = false,
  tab: openedTab = null,
  onClose,
  onSignedIn,
}: {
  target: SignInTarget;
  /** The server's sign-in options, when they were asked for already. */
  loaded?: UpstreamSignInOptions | null;
  /** AI apps get this server's tools; false for one only an import reads. */
  shared?: boolean;
  /** Go straight to the service's page where nothing has to be entered: the
   * click that opened this dialog already asked for the sign-in. Needs
   * `loaded`. */
  autoStart?: boolean;
  /** The tab that click opened, for the service's page. */
  tab?: ServiceTab | null;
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
  const [busy, setBusy] = useState<"start" | "finish" | "client" | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The service's page is open in a tab, as far as palaia can tell.
  const [tabOpen, setTabOpen] = useState(false);
  const tab = useRef<ServiceTab | null>(openedTab);
  const closeTab = useCallback(() => {
    tab.current?.close();
    tab.current = null;
    setTabOpen(false);
  }, []);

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
    closeTab();
    window.focus();
    // An import goes on right here; no AI app got tools to tell about.
    if (shared) toast.show(t.signedInToast(name));
    onSignedIn();
  }, [closeTab, toast, t, name, shared, onSignedIn]);

  // The page around the dialog may render again while the hub finishes the
  // sign-in; its answer must still reach the callback of the moment.
  const latestDone = useRef(done);
  useEffect(() => {
    latestDone.current = done;
  }, [done]);

  const paste = started?.return_via === "paste";

  // The service's page returns to palaia in another tab. Ask until it has,
  // and at once when the owner comes back here: a browser slows the timers
  // of a tab in the background.
  const asking = useRef(false);
  useEffect(() => {
    if (!started || started.return_via === "paste") return;
    const expiresAt = started.expires_at;
    let over = false;
    async function ask() {
      if (asking.current) return;
      asking.current = true;
      try {
        const { waiting } = await api.finishUpstreamSignIn(key, expiresAt);
        if (!waiting && !over) {
          over = true;
          latestDone.current();
        }
      } catch (err) {
        // The hub refused the answer or no longer waits for one: start again.
        // Anything else (the network, a restart) may pass.
        if (!over && err instanceof ApiError && err.status === 400) {
          over = true;
          closeTab();
          setError(describeApiError(err));
          setStarted(null);
        }
      } finally {
        asking.current = false;
      }
    }
    const onFocus = () => void ask();
    const timer = window.setInterval(onFocus, RETURN_POLL_MS);
    window.addEventListener("focus", onFocus);
    return () => {
      over = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [started, key, closeTab]);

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

  async function start(pasteInstead = false) {
    if (!seen) return;
    // Before anything is awaited: later the browser would block the tab. With
    // a pasted address the owner first reads what to do, then opens the page.
    if (!pasteInstead) tab.current ??= openServiceTab(t.starting);
    setBusy("start");
    setError(null);
    try {
      const scopes = [...new Set([...offered.filter((s) => chosen.has(s)), ...typedScopes(extra)])];
      const next = await api.startUpstreamSignIn(key, scopes, seen, pasteInstead);
      // With a pasted address the owner first reads what to do with it.
      if (next.return_via === "paste") closeTab();
      else setTabOpen(tab.current?.show(next.authorization_url) ?? false);
      setStarted(next);
    } catch (err) {
      closeTab();
      setError(describeApiError(err));
      if (changedSinceShown(err)) void fetchOptions();
    } finally {
      setBusy(null);
    }
  }

  // Only with a client palaia registers itself: one the owner registered may
  // hold a mistake, which is corrected in the form.
  const [auto] = useState(autoStart && loaded?.registration === "dynamic");
  // Once, also when React runs the effect twice.
  const settled = useRef(false);
  useEffect(() => {
    if (settled.current) return;
    settled.current = true;
    if (auto) void Promise.resolve().then(() => start());
    else {
      tab.current?.close();
      tab.current = null;
    }
  });

  function close() {
    closeTab();
    onClose();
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

  // On the way to the service's page: nothing to choose, nothing to click.
  const starting = auto && !started && !error;

  let footer = (
    <>
      <Button onClick={close}>{t.cancel}</Button>
      {options && !needsClient && !started && !starting ? (
        <Button variant="primary" onClick={() => void start()} loading={busy === "start"}>
          {busy === "start" ? t.starting : t.start}
        </Button>
      ) : null}
    </>
  );
  if (started) {
    footer = (
      <>
        <Button onClick={close}>{t.cancel}</Button>
        {paste ? (
          <Button
            variant="primary"
            onClick={() => void finish()}
            loading={busy === "finish"}
            disabled={address.trim() === ""}
          >
            {busy === "finish" ? t.finishing : t.finish}
          </Button>
        ) : null}
      </>
    );
  }

  return (
    <Dialog
      open
      onClose={close}
      title={t.title(target.name)}
      description={started || starting ? undefined : t.description}
      size="form"
      footer={footer}
    >
      <div className="stack stack--3" data-testid="sign-in-dialog">
        {loadError ? (
          <p className="field__error" role="alert">
            {t.cannotStart(loadError)}
          </p>
        ) : !options || starting ? (
          <p className="t-muted">{options ? t.starting : t.loading}</p>
        ) : started ? (
          <>
            <p role="status">
              {paste ? t.pasteSteps : tabOpen ? t.tabSteps(options.issuer) : t.returnSteps}
            </p>
            {tabOpen ? null : (
              <p className="t-sm">
                {t.signsInAt} <code>{options.issuer}</code>
              </p>
            )}
            <div>
              <a
                className={buttonClass({ variant: tabOpen ? "secondary" : "primary", size: "sm" })}
                href={started.authorization_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(event) => {
                  // Opened by palaia, the tab can close itself at the end.
                  const next = openServiceTab(t.starting);
                  if (!next) return;
                  event.preventDefault();
                  closeTab();
                  tab.current = next;
                  setTabOpen(next.show(started.authorization_url));
                }}
              >
                {tabOpen ? t.openAgain : t.openPage}
              </a>
            </div>
            {paste ? (
              <Field label={t.pasteLabel}>
                <Input
                  value={address}
                  autoComplete="off"
                  spellCheck={false}
                  onChange={(event) => setAddress(event.target.value)}
                />
              </Field>
            ) : options.registration === "pre-registered" ? null : (
              <p className="t-sm t-muted">
                {t.pageFails}{" "}
                <Button size="sm" onClick={() => void start(true)} loading={busy === "start"}>
                  {t.pasteInstead}
                </Button>
              </p>
            )}
          </>
        ) : (
          <>
            {shared ? (
              <Callout tone="warn" title={t.actsAsYouTitle}>
                {t.actsAsYou}
              </Callout>
            ) : null}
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
                <ClientForm
                  intro={t.clientText}
                  upstreamKey={key}
                  options={options}
                  onSaved={load}
                  onChanged={changed}
                />
              </Callout>
            ) : (
              <Disclosure summary={t.advanced} defaultOpen={stepUp.length > 0}>
                <div className="stack stack--3">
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
                    <div className="stack stack--2 t-sm t-muted">
                      <p>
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
                      <p>
                        {t.returnsTo} <code>{options.redirect_uri}</code>
                      </p>
                      {options.return_via === "dashboard" &&
                      !options.redirect_uri.startsWith(`${window.location.origin}/`) ? (
                        <p>{t.returnsElsewhere}</p>
                      ) : null}
                    </div>
                  ) : (
                    <Disclosure summary={t.ownClient}>
                      <ClientForm
                        intro={t.ownClientText}
                        upstreamKey={key}
                        options={options}
                        onSaved={load}
                        onChanged={changed}
                      />
                    </Disclosure>
                  )}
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
      </div>
    </Dialog>
  );
}
