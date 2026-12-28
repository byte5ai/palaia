/**
 * Memories › Import, "Connect directly" (issue 1301): choose a server palaia
 * is connected to, or enter an address. A new server is connected without
 * giving any AI app its tools. Whether it wants a sign-in is found out by
 * asking it: one that refuses gets the sign-in dialog of the Add-ons page
 * (SPEC-706), unless an access key was entered, which goes into the hub's
 * secret store and never comes back here.
 *
 * `ImportService` is the same step for a service read through its own API:
 * its address, filled in where there is a hosted one, and its access key.
 */
import { useEffect, useRef, useState } from "react";

import { Button, Callout, Disclosure, Field, LabeledInput } from "../components";
import type { GatewayUpstream, LiveServer } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useLocale, useMessages } from "../lib/i18n";
import { SignInDialog } from "./AddonSignIn";
import { needsSignIn, type SignInTarget } from "./addonSignInState";
import { importMessages } from "./ImportMemories.messages";

const NEW = "";

/** A free key for a new connection to `source`. */
function freeKey(source: string, taken: Set<string>): string {
  const base = `import-${source}`;
  let key = base;
  for (let n = 2; taken.has(key); n += 1) key = `${base}-${n}`;
  return key;
}

/** The host of a web address, or "" when it is none. */
function hostOf(address: string): string {
  try {
    const url = new URL(address.trim());
    return /^https?:$/.test(url.protocol) ? url.host : "";
  } catch {
    return "";
  }
}

export function ImportLive({
  source,
  label,
  exampleUrl,
  disabled,
  checking,
  onReady,
}: {
  source: string;
  label: string;
  exampleUrl: string;
  /** An import is running or being started. */
  disabled: boolean;
  checking: boolean;
  /** The server with this key is connected (and signed in): read it. */
  onReady: (key: string) => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [servers, setServers] = useState<LiveServer[]>([]);
  const [chosen, setChosen] = useState(NEW);
  const [address, setAddress] = useState("");
  const [accessKey, setAccessKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [signIn, setSignIn] = useState<SignInTarget | null>(null);
  /** The connection made here that waits for its first sign-in: only then
   * does it show whether it can be read. */
  const [made, setMade] = useState<string | null>(null);
  const finishing = useRef(false);

  useEffect(() => {
    let cancelled = false;
    api
      .liveServers(source)
      .then((found) => {
        if (cancelled) return;
        setServers(found);
        // One that is ready is the likely one; one that only waits for a
        // sign-in may be anything, so it is offered, not chosen.
        setChosen(found.find((server) => !server.sign_in_needed)?.key ?? NEW);
      })
      .catch(() => {
        // Nothing to offer: an address can still be entered.
      });
    return () => {
      cancelled = true;
    };
  }, [source]);

  /** Whether the server just connected as `key` can be read as `source`.
   * One that cannot is disconnected again, with a message. */
  async function keepIfReadable(key: string, withSecret: boolean): Promise<boolean> {
    if ((await api.liveServers(source)).some((server) => server.key === key)) return true;
    await disconnect(key, withSecret);
    setProblem(t.liveWrongTool(label));
    return false;
  }

  async function disconnect(key: string, withSecret: boolean) {
    await api.disconnectGatewayUpstream(key);
    if (withSecret) await api.deleteUnusedSecret(key);
    setServers((list) => list.filter((server) => server.key !== key));
    setChosen((current) => (current === key ? NEW : current));
  }

  /** Connect the address entered; the server, or null when a message or the
   * sign-in dialog is shown instead. */
  async function connect(): Promise<string | null> {
    const existing = await api.listGatewayUpstreams();
    const url = address.trim();
    const typedKey = accessKey.trim();
    const same = existing.find((upstream) => upstream.kind === "http" && upstream.target === url);
    if (same && !typedKey) {
      return askSignIn(same) ? null : same.key;
    }
    const key = freeKey(source, new Set(existing.map((upstream) => upstream.key)));
    const base = { key, kind: "http" as const, display_name: `${label} (${hostOf(url)})`, url };
    if (typedKey) await api.storeSecret(key, typedKey);
    let connected: GatewayUpstream;
    try {
      connected = await api.connectGatewayUpstream(
        typedKey ? { ...base, auth: { secret_name: key } } : base,
      );
    } catch (err) {
      if (typedKey) await api.deleteUnusedSecret(key).catch(() => undefined);
      throw err;
    }
    if (connected.up) {
      if (!(await keepIfReadable(key, typedKey !== ""))) return null;
      setAccessKey("");
      return key;
    }
    // Nothing that does not work stays behind.
    await disconnect(key, typedKey !== "");
    if (!connected.sign_in_refused) {
      setProblem(t.liveNoAnswer(connected.status));
      return null;
    }
    if (typedKey) {
      setProblem(t.liveKeyRefused);
      return null;
    }
    connected = await api.connectGatewayUpstream({ ...base, oauth: {} });
    try {
      await api.getUpstreamSignInOptions(key);
    } catch (err) {
      await disconnect(key, false);
      setProblem(t.liveNoSignIn(describeApiError(err, locale)));
      return null;
    }
    setMade(key);
    setServers((list) => [...list, { key, name: base.display_name, sign_in_needed: true }]);
    setChosen(key);
    return askSignIn(connected) ? null : key;
  }

  function askSignIn(upstream: GatewayUpstream): boolean {
    if (!needsSignIn(upstream.sign_in)) return false;
    setSignIn({
      upstreamKey: upstream.key,
      name: upstream.display_name,
      signIn: upstream.sign_in ?? null,
    });
    return true;
  }

  /** The dialog may report one sign-in twice: it looks again whenever the
   * window gets the focus. */
  async function signedIn(key: string) {
    if (finishing.current) return;
    finishing.current = true;
    setSignIn(null);
    setBusy(true);
    setProblem(null);
    try {
      if (made === key) {
        if (!(await keepIfReadable(key, false))) return;
        setMade(null);
      }
      setServers((list) =>
        list.map((server) => (server.key === key ? { ...server, sign_in_needed: false } : server)),
      );
      onReady(key);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    finishing.current = false;
    setBusy(true);
    setProblem(null);
    try {
      if (chosen === NEW) {
        const key = await connect();
        if (key) onReady(key);
        return;
      }
      const upstream = (await api.listGatewayUpstreams()).find((item) => item.key === chosen);
      if (!upstream || !askSignIn(upstream)) onReady(chosen);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {servers.length > 0 ? (
        <Field label={t.liveServerLabel} hint={t.liveServerHint}>
          <select
            className="input input--short"
            value={chosen}
            disabled={disabled || busy}
            onChange={(event) => {
              setChosen(event.target.value);
              setProblem(null);
            }}
          >
            {servers.map((server) => (
              <option key={server.key} value={server.key}>
                {server.sign_in_needed ? t.liveSignInNeeded(server.name) : server.name}
              </option>
            ))}
            <option value={NEW}>{t.liveOther}</option>
          </select>
        </Field>
      ) : null}
      {chosen === NEW ? (
        <>
          <LabeledInput
            label={t.liveAddressLabel(label)}
            hint={t.liveAddressHint(exampleUrl)}
            type="url"
            inputMode="url"
            value={address}
            disabled={disabled || busy}
            onChange={(event) => setAddress(event.target.value)}
          />
          <Disclosure summary={t.liveKeySummary}>
            <LabeledInput
              label={t.liveKeyLabel}
              hint={t.liveKeyHint}
              optional
              type="password"
              autoComplete="new-password"
              value={accessKey}
              disabled={disabled || busy}
              onChange={(event) => setAccessKey(event.target.value)}
            />
          </Disclosure>
        </>
      ) : null}
      <p className="t-sm t-muted">{t.liveReadOnly(label)}</p>
      {problem ? (
        <Callout tone="error" title={t.errorTitle} role="alert">
          {problem}
        </Callout>
      ) : null}
      <div className="row">
        <Button
          variant="primary"
          disabled={disabled || busy || (chosen === NEW && !hostOf(address))}
          onClick={() => void check()}
        >
          {busy ? t.liveConnecting : checking ? t.checking : t.check}
        </Button>
      </div>
      {signIn ? (
        <SignInDialog
          target={signIn}
          onClose={() => setSignIn(null)}
          onSignedIn={() => void signedIn(signIn.upstreamKey)}
        />
      ) : null}
    </>
  );
}

export function ImportService({
  label,
  address: initial,
  exampleUrl,
  keyRequired,
  disabled,
  checking,
  onReady,
}: {
  label: string;
  /** Where the hosted service answers, "" when there is none. */
  address: string;
  exampleUrl: string;
  keyRequired: boolean;
  disabled: boolean;
  checking: boolean;
  onReady: (address: string, accessKey: string) => void;
}) {
  const t = useMessages(importMessages);
  const [address, setAddress] = useState(initial);
  const [accessKey, setAccessKey] = useState("");
  return (
    <>
      <LabeledInput
        label={t.liveAddressLabel(label)}
        hint={initial ? t.serviceHostedHint : t.serviceAddressHint(exampleUrl)}
        type="url"
        inputMode="url"
        value={address}
        disabled={disabled}
        onChange={(event) => setAddress(event.target.value)}
      />
      <LabeledInput
        label={t.liveKeyLabel}
        hint={t.serviceKeyHint(label)}
        optional={!keyRequired}
        type="password"
        autoComplete="new-password"
        value={accessKey}
        disabled={disabled}
        onChange={(event) => setAccessKey(event.target.value)}
      />
      <p className="t-sm t-muted">{t.serviceReadOnly(label)}</p>
      <div className="row">
        <Button
          variant="primary"
          disabled={disabled || !hostOf(address) || (keyRequired && !accessKey.trim())}
          onClick={() => {
            onReady(address.trim(), accessKey);
          }}
        >
          {checking ? t.checking : t.check}
        </Button>
      </div>
    </>
  );
}
