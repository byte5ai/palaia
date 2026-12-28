/**
 * Memories › Import, "Connect directly" (issue 1301): choose a server palaia
 * is connected to, or enter an address. A new server is connected without
 * giving any AI app its tools. Whether it wants a sign-in is found out by
 * asking it: one that refuses gets the sign-in dialog of the Add-ons page
 * (SPEC-706), unless an access key was entered, which goes into the hub's
 * secret store and never comes back here. A connection made here that the
 * import cannot use (another kind of server, one without a sign-in) is
 * removed again (issue 1309).
 *
 * `ImportService` is the same step for a service read through its own API:
 * its address, filled in where there is a hosted one, and its access key.
 */
import { useEffect, useState } from "react";

import { Button, Callout, Disclosure, Field, LabeledInput } from "../components";
import type { GatewayUpstream, LiveServer, UpstreamSignInOptions } from "../lib/api/client";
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

/** Whether `freeKey` made this key: a connection for this import. */
function madeHere(key: string, source: string): boolean {
  const base = `import-${source}`;
  return key === base || (key.startsWith(`${base}-`) && /^\d+$/.test(key.slice(base.length + 1)));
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
  const [signIn, setSignIn] = useState<
    (SignInTarget & { options: UpstreamSignInOptions }) | null
  >(null);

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

  /** Connect the address entered; the server, or null when a message or the
   * sign-in dialog is shown instead. */
  async function connect(): Promise<string | null> {
    const existing = await api.listGatewayUpstreams();
    const url = address.trim();
    const typedKey = accessKey.trim();
    const same = existing.find((upstream) => upstream.kind === "http" && upstream.target === url);
    if (same && !typedKey) return ready(same, false);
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
    if (connected.up) return ready(connected, true);
    await remove(key);
    if (!connected.sign_in_refused) {
      setProblem(t.liveNoAnswer(connected.status));
      return null;
    }
    if (typedKey) {
      setProblem(t.liveKeyRefused);
      return null;
    }
    connected = await api.connectGatewayUpstream({ ...base, oauth: {} });
    return ready(connected, true);
  }

  /** Nothing that does not work stays behind: neither the connection nor
   * the access key stored for it. */
  async function remove(key: string) {
    setServers((list) => list.filter((server) => server.key !== key));
    setChosen(NEW);
    await api.disconnectGatewayUpstream(key);
    await api.deleteUnusedSecret(key).catch(() => undefined); // there may be none
  }

  /** The key of a connected server the import can read, or null when the
   * sign-in dialog or a message is shown instead. `ours`: it was connected
   * for this import, so it goes again when it is of no use for it. */
  async function ready(upstream: GatewayUpstream, ours: boolean): Promise<string | null> {
    const { key, display_name: name } = upstream;
    if (needsSignIn(upstream.sign_in)) {
      let options: UpstreamSignInOptions;
      try {
        options = await api.getUpstreamSignInOptions(key);
      } catch (err) {
        if (ours) await remove(key);
        setProblem(t.liveNoSignIn(describeApiError(err, locale)));
        return null;
      }
      setServers((list) =>
        list.some((server) => server.key === key)
          ? list
          : [...list, { key, name, sign_in_needed: true }],
      );
      setChosen(key);
      setSignIn({ upstreamKey: key, name, signIn: upstream.sign_in ?? null, options });
      return null;
    }
    let usable = false;
    try {
      usable = (await api.liveServers(source)).some((server) => server.key === key);
    } finally {
      if (!usable && ours) await remove(key);
    }
    if (!usable) {
      setProblem(t.liveOtherTool(label));
      return null;
    }
    setAccessKey("");
    return key;
  }

  /** Signed in: only now does the server say what it offers. */
  async function signedIn(key: string) {
    setSignIn(null);
    setBusy(true);
    setProblem(null);
    const ours = madeHere(key, source);
    try {
      const upstream = await api.probeGatewayUpstream(key);
      if (!upstream.up && !needsSignIn(upstream.sign_in)) {
        if (ours) await remove(key);
        setProblem(t.liveNoAnswer(upstream.status));
        return;
      }
      if (!(await ready(upstream, ours))) return;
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
    setBusy(true);
    setProblem(null);
    try {
      if (chosen === NEW) {
        const key = await connect();
        if (key) onReady(key);
        return;
      }
      const upstream = (await api.listGatewayUpstreams()).find((item) => item.key === chosen);
      if (!upstream || !needsSignIn(upstream.sign_in)) onReady(chosen);
      else await ready(upstream, madeHere(chosen, source));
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
          loaded={signIn.options}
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
