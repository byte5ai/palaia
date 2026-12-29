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
import { useEffect, useRef, useState } from "react";

import { Button, Callout, Disclosure, Field, LabeledInput } from "../components";
import type { GatewayUpstream, LiveServer, UpstreamSignInOptions } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useLocale, useMessages } from "../lib/i18n";
import { openServiceTab, type ServiceTab } from "../lib/serviceTab";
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

/** A name for the access key that nothing on the hub uses yet: storing it
 * never replaces a secret of the owner's, and removing it never deletes one. */
function freeSecret(key: string): string {
  const random = crypto.getRandomValues(new Uint8Array(6));
  return `${key}.${[...random].map((byte) => byte.toString(16).padStart(2, "0")).join("")}`;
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
    (SignInTarget & { options: UpstreamSignInOptions; shared: boolean; tab: ServiceTab | null }) | null
  >(null);
  // Opened with the click on "Connect" where a sign-in is due, so nothing
  // more has to be clicked before the service's page.
  const tab = useRef<ServiceTab | null>(null);
  // The connections made on this page that have not worked yet, and the secret
  // stored for each. Only these go again; a name says nothing about that.
  const made = useRef(new Map<string, string | null>());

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
    if (same && !typedKey) return ready(same);
    const key = freeKey(source, new Set(existing.map((upstream) => upstream.key)));
    const base = { key, kind: "http" as const, display_name: `${label} (${hostOf(url)})`, url };
    const secret = typedKey ? freeSecret(key) : null;
    if (secret) await api.storeSecret(secret, typedKey);
    let connected: GatewayUpstream;
    try {
      connected = await api.connectGatewayUpstream(
        secret ? { ...base, auth: { secret_name: secret } } : base,
      );
    } catch (err) {
      if (secret) await api.deleteUnusedSecret(secret).catch(() => undefined);
      throw err;
    }
    made.current.set(key, secret);
    if (connected.up) return ready(connected);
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
    made.current.set(key, null);
    return ready(connected);
  }

  /** Nothing made here that does not work stays behind: neither the
   * connection nor the access key stored for it. Any other one stays. */
  async function remove(key: string) {
    const secret = made.current.get(key);
    if (secret === undefined) return;
    setServers((list) => list.filter((server) => server.key !== key));
    setChosen(NEW);
    await api.disconnectGatewayUpstream(key);
    made.current.delete(key);
    if (secret) await api.deleteUnusedSecret(secret).catch(() => undefined);
  }

  /** The key of a connected server the import can read, or null when the
   * sign-in dialog or a message is shown instead. */
  async function ready(upstream: GatewayUpstream): Promise<string | null> {
    const { key, display_name: name } = upstream;
    if (needsSignIn(upstream.sign_in)) {
      let options: UpstreamSignInOptions;
      try {
        options = await api.getUpstreamSignInOptions(key);
      } catch (err) {
        await remove(key);
        setProblem(t.liveNoSignIn(describeApiError(err, locale)));
        return null;
      }
      setServers((list) =>
        list.some((server) => server.key === key)
          ? list
          : [...list, { key, name, sign_in_needed: true }],
      );
      setChosen(key);
      setSignIn({
        upstreamKey: key,
        name,
        signIn: upstream.sign_in ?? null,
        options,
        shared: upstream.profiles.length > 0,
        tab: tab.current,
      });
      tab.current = null; // The dialog's now.
      return null;
    }
    let usable = false;
    try {
      usable = (await api.liveServers(source)).some((server) => server.key === key);
    } finally {
      if (!usable) await remove(key);
    }
    if (!usable) {
      setProblem(t.liveOtherTool(label));
      return null;
    }
    // It works, so it stays: no later trouble on this page removes it.
    made.current.delete(key);
    setAccessKey("");
    return key;
  }

  /** Signed in: only now does the server say what it offers. */
  async function signedIn(key: string) {
    setSignIn(null);
    setBusy(true);
    setProblem(null);
    try {
      const upstream = await api.probeGatewayUpstream(key);
      if (!upstream.up && !needsSignIn(upstream.sign_in)) {
        await remove(key);
        setProblem(t.liveNoAnswer(upstream.status));
        return;
      }
      if (!(await ready(upstream))) return;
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
    tab.current = null;
    // A new https address without an access key almost always wants a sign-in,
    // and by the time that is known no browser opens a tab any more.
    const signInDue =
      chosen === NEW
        ? !accessKey.trim() && /^https:/i.test(address.trim())
        : servers.some((server) => server.key === chosen && server.sign_in_needed);
    if (signInDue) {
      tab.current = openServiceTab(t.liveConnecting);
    }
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
      else await ready(upstream);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      tab.current?.close();
      tab.current = null;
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
          {busy ? t.liveConnecting : checking ? t.liveReading : t.liveConnect}
        </Button>
      </div>
      {signIn ? (
        <SignInDialog
          target={signIn}
          loaded={signIn.options}
          shared={signIn.shared}
          onClose={() => setSignIn(null)}
          autoStart
          tab={signIn.tab}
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
      <div className="row">
        <Button
          variant="primary"
          disabled={disabled || !hostOf(address) || (keyRequired && !accessKey.trim())}
          onClick={() => {
            onReady(address.trim(), accessKey);
          }}
        >
          {checking ? t.liveReading : t.liveConnect}
        </Button>
      </div>
    </>
  );
}
