/**
 * Connecting palaia to another tool's server for an import (issue 1301). A
 * new server is connected without giving any AI app its tools. Whether it
 * wants a sign-in is found out by asking it: one that refuses gets the
 * sign-in dialog of the Add-ons page (SPEC-706), unless an access key was
 * entered, which goes into the hub's secret store and never comes back here.
 * A connection made here that the import cannot use (another kind of server,
 * one without a sign-in, a sign-in given up) is removed again (issue 1309).
 */
import { useRef, useState } from "react";

import type { GatewayUpstream, UpstreamSignInOptions } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { openServiceTab, type ServiceTab } from "../../lib/serviceTab";
import { SignInDialog } from "../AddonSignIn";
import { needsSignIn, type SignInTarget } from "../addonSignInState";
import { importMessages } from "./messages";

/** What the key of a connection made for an import starts with. */
export const IMPORT_KEY = "import-";

/** A free key for a new connection to `source`. */
function freeKey(source: string, taken: Set<string>): string {
  const base = `${IMPORT_KEY}${source}`;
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
export function hostOf(address: string): string {
  try {
    const url = new URL(address.trim());
    return /^https?:$/.test(url.protocol) ? url.host : "";
  } catch {
    return "";
  }
}

/** Connect to a server of `source` and hand it to `onReady` once palaia can
 * read it. */
export function useConnection({
  source,
  label,
  onReady,
}: {
  source: string;
  label: string;
  onReady: (key: string) => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [signIn, setSignIn] = useState<
    (SignInTarget & { options: UpstreamSignInOptions; shared: boolean; tab: ServiceTab | null }) | null
  >(null);
  // Opened with the click where a sign-in is due, so nothing more has to be
  // clicked before the service's page.
  const tab = useRef<ServiceTab | null>(null);
  // The connections made on this page that have not worked yet, and the secret
  // stored for each. Only these go again; a name says nothing about that.
  const made = useRef(new Map<string, string | null>());

  /** Connect a new address; the server, or null when a message or the sign-in
   * dialog is shown instead. */
  async function add(address: string, accessKey: string): Promise<string | null> {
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
      setProblem(t.noAnswer(connected.status));
      return null;
    }
    if (typedKey) {
      setProblem(t.keyRefused);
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
        setProblem(t.noSignIn(describeApiError(err, locale)));
        return null;
      }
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
      setProblem(t.otherTool(label));
      return null;
    }
    // It works, so it stays: no later trouble on this page removes it.
    made.current.delete(key);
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
        setProblem(t.noAnswer(upstream.status));
        return;
      }
      if (!(await ready(upstream))) return;
      onReady(key);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  /** Run `work` with a click's right to open a tab, when a sign-in may be
   * due: by the time that is known no browser opens one any more. */
  async function run(signInDue: boolean, work: () => Promise<string | null>) {
    tab.current = signInDue ? openServiceTab(t.connecting) : null;
    setBusy(true);
    setProblem(null);
    try {
      const key = await work();
      if (key) onReady(key);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      tab.current?.close();
      tab.current = null;
      setBusy(false);
    }
  }

  return {
    busy,
    problem,
    /** Read the server at a new address. An https address without an access
     * key almost always wants a sign-in. */
    connect: (address: string, accessKey: string) =>
      run(!accessKey.trim() && /^https:/i.test(address.trim()), () => add(address, accessKey)),
    /** Read a server palaia is connected to. */
    read: (key: string, signInNeeded: boolean) =>
      run(signInNeeded, async () => {
        const upstream = (await api.listGatewayUpstreams()).find((item) => item.key === key);
        return !upstream || !needsSignIn(upstream.sign_in) ? key : ready(upstream);
      }),
    /** The sign-in, while one is open: to be rendered by the page. */
    dialog: signIn ? (
      <SignInDialog
        target={signIn}
        loaded={signIn.options}
        shared={signIn.shared}
        onClose={() => {
          setSignIn(null);
          // Not signed in: a connection made for it here is of no use.
          void remove(signIn.upstreamKey).catch(() => undefined);
        }}
        autoStart
        tab={signIn.tab}
        onSignedIn={() => void signedIn(signIn.upstreamKey)}
      />
    ) : null,
  };
}

/** Disconnect a server that only an import uses, with the access key palaia
 * stored for it. */
export async function disconnect(upstream: GatewayUpstream): Promise<void> {
  await api.disconnectGatewayUpstream(upstream.key);
  for (const secret of upstream.secret_names) {
    if (secret.startsWith(`${upstream.key}.`)) {
      await api.deleteUnusedSecret(secret).catch(() => undefined);
    }
  }
}

/** Whether nothing but an import uses this connection, so the import page
 * may remove it: no AI app has its tools. */
export function onlyForImport(upstream: GatewayUpstream): boolean {
  return upstream.key.startsWith(IMPORT_KEY) && upstream.profiles.length === 0;
}
