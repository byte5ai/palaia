/**
 * AI apps › Apps (SPEC-110 #3, report §3.5): every app palaia supports as one
 * table row — name, how it connects, status, last request — with the apps in
 * use first. A row's button opens that app's way to connect in a side panel
 * (`/apps?app=<id>`, so the panel can be linked to). An app that cannot work
 * in the current mode says why and links to the setting that fixes it;
 * nothing here is a dead end.
 */
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import "./apps.css";

import { AddToClaudeButton } from "../components/AddToClaudeButton";
import { Button, IconButton, LinkButton } from "../components/Button";
import { Callout } from "../components/Callout";
import { Card, CardBody, CardFoot, CardHeader } from "../components/Card";
import { ConnectPanel, ToolSetPicker } from "../components/ConnectPanel";
import { ConfirmDialog, Dialog } from "../components/Dialog";
import { Disclosure } from "../components/Disclosure";
import { ErrorState, LoadingState } from "../components/EmptyState";
import { SkillPanel } from "../components/SkillPanel";
import { StatusPill, type StatusTone } from "../components/StatusPill";
import { useToast } from "../components/Toast";
import type { GatewayProfile, SignedInApp, TokenInfo } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import {
  CLIENTS,
  type ClientEntry,
  clientOfSignIn,
  desktopSignInIssuer,
  type DownloadClient,
  type HubMode,
  type NotYetClient,
  requestSinceSignIn,
  whenToUse,
} from "../lib/clients";
import { clientMessages, clientText } from "../lib/clients.messages";
import { nearbyCode } from "../lib/clipboard";
import { saveBlob } from "../lib/download";
import { describeApiError } from "../lib/errors";
import { exactTime, timeAgo } from "../lib/format";
import { copyAndTell } from "../lib/useCopy";
import { type Locale, messagesFor, useLocale, useMessages } from "../lib/i18n";
import { clientsPageMessages } from "./Clients.messages";
import { CopyIcon, DownloadIcon } from "../shell/icons";
import { ManagePalaiaCard } from "./ManagePalaiaCard";
import { connectionsOf } from "./manageConnections";
import { MemoryUseCard } from "./MemoryUse";
import { SignedInList } from "./SignedInList";

interface AppStatus {
  tone: StatusTone;
  label: string;
  line: string;
  /** How the app connects, in a few words: the table's second column. */
  how: string;
  /** Nothing has happened with this app yet. The table says "Not connected"
   * in plain text instead of repeating a pill on every such row. */
  untouched: boolean;
  lastUsed: string | null;
  /** Issue 703: signed in with the owner's account (no access key), since when. */
  signedInAt: string | null;
}

/** The app's sign-ins with the owner's account, newest first. */
function signInsOf(client: ClientEntry, signIns: SignedInApp[]): SignedInApp[] {
  return signIns.filter((entry) => clientOfSignIn(entry).id === client.id);
}

/** The newest of some ISO 8601 times, `null` for none. */
function newest(times: (string | null | undefined)[]): string | null {
  return times.filter((t): t is string => Boolean(t)).sort().pop() ?? null;
}

/** The live keys of an app, newest use first. */
function liveKeys(tokens: TokenInfo[], name: string): TokenInfo[] {
  return tokens
    .filter((t) => t.name === name && !t.revoked_at)
    .sort((a, b) => (b.last_used_at ?? "").localeCompare(a.last_used_at ?? ""));
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function statusOf(
  client: ClientEntry,
  keys: TokenInfo[],
  mode: HubMode | null,
  cloudReady: boolean,
  signIns: SignedInApp[] = [],
  locale: Locale = "en",
): AppStatus {
  const t = messagesFor(clientsPageMessages, locale);
  const ct = messagesFor(clientMessages, locale);
  // Issue 589: a signed-in app's last request counts like a key's.
  const mine = signInsOf(client, signIns);
  const lastUsed = newest([
    keys.find((k) => k.last_used_at)?.last_used_at,
    ...mine.map(requestSinceSignIn),
  ]);
  // A cloud app reaches palaia only while cloud access and sign-in are on;
  // then its sign-in counts like any other app's (below).
  if (client.kind === "notYet" && !(cloudReady && mine.length > 0)) {
    const base = { how: t.connectsFromInternet, untouched: false, lastUsed: null, signedInAt: null };
    if (cloudReady && client.oauthConnect) {
      return {
        ...base,
        tone: "neutral",
        label: t.readyToConnect,
        line: t.signsInWithAccount,
        how: t.signsInWithAccount,
        untouched: true,
      };
    }
    if (mode === "locked") {
      return { ...base, tone: "warn", label: t.needsCloudMode, line: t.connectsFromInternet };
    }
    if (mode === null) {
      return { ...base, tone: "neutral", label: t.connectsFromInternet, line: clientText(client.subtitle, ct), untouched: true };
    }
    return { ...base, tone: "warn", label: t.needsSignIn, line: t.turnOnSignInFirst };
  }
  const how = client.kind === "notYet" ? t.signsInWithAccount
    : client.kind === "download" ? t.oneClickDownload
    : client.desktopSetup ? t.onPrivateNetwork : capitalize(clientText(client.estimate, ct));
  const signedIn = mine[0]?.signed_in_at ?? null;
  if (lastUsed) {
    const byKey = keys.some((k) => k.last_used_at);
    return {
      tone: "ok",
      label: t.connected,
      line: t.lastRequest(timeAgo(lastUsed, undefined, locale)),
      how: byKey || !signedIn ? how : t.signsInWithAccount,
      untouched: false,
      lastUsed,
      signedInAt: signedIn,
    };
  }
  if (signedIn && client.kind === "guided" && client.desktopSetup) {
    return {
      tone: "info",
      label: t.waitingForFirstUse,
      line: t.signedIn(timeAgo(signedIn, undefined, locale)),
      how: t.signsInWithAccount,
      untouched: false,
      lastUsed: null,
      signedInAt: null,
    };
  }
  if (signedIn) {
    return {
      tone: "ok",
      label: t.connected,
      line: t.signedIn(timeAgo(signedIn, undefined, locale)),
      how: t.signsInWithAccount,
      untouched: false,
      lastUsed,
      signedInAt: signedIn,
    };
  }
  if (keys.length > 0) {
    return {
      tone: "info",
      label: t.waitingForFirstUse,
      line: t.keyCreatedNoRequest,
      how,
      untouched: false,
      lastUsed,
      signedInAt: null,
    };
  }
  return { tone: "neutral", label: t.readyToConnect, line: how, how, untouched: true, lastUsed, signedInAt: null };
}

/** Two letters that stand for an app in its row. Not a logo: palaia shows no
 * third-party marks (system.md §1.5). */
function monogram(client: ClientEntry): string {
  if (client.id === "generic") return "+";
  const words = client.name.split(/[^A-Za-z0-9]+/).filter(Boolean);
  const letters = words.length > 1 ? words[0]![0]! + words[1]![0]! : words[0]!.slice(0, 2);
  return letters.charAt(0).toUpperCase() + letters.charAt(1);
}

/** What a row's button says: what opening the panel is for. */
function actionLabel(
  client: ClientEntry,
  keys: TokenInfo[],
  status: AppStatus,
  locale: Locale,
): string {
  const t = messagesFor(clientsPageMessages, locale);
  if (keys.length > 0 || status.signedInAt) return t.manage;
  if (client.kind === "notYet" && !status.untouched) return t.howToConnect;
  return t.connect;
}

/** Claude Desktop (SPEC-306): a signed extension built for this palaia on
 * every download, with the address inside, and a new access key unless
 * palaia's sign-in is on (then it signs in in the browser instead, issue
 * 1059; `mcpb/routes.py`). Fetched through the API client, so an expired
 * session goes to sign-in and a refusal is shown in palaia's words (issue
 * 382). */
function DesktopCard({
  client,
  keys,
  status,
  profiles,
  signInActive,
  onDownloaded,
  onRevoked,
}: {
  client: DownloadClient;
  keys: TokenInfo[];
  status: AppStatus;
  profiles: GatewayProfile[];
  /** Whether palaia's sign-in runs; `null` while unknown. */
  signInActive: boolean | null;
  /** A download may have made a new access key: look again. */
  onDownloaded: () => void;
  onRevoked: (ids: string[]) => void;
}) {
  const toast = useToast();
  const t = useMessages(clientsPageMessages);
  const locale = useLocale();
  const [profile, setProfile] = useState(profiles[0]?.path ?? "default");
  const [downloading, setDownloading] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const lastUsed = keys.find((k) => k.last_used_at)?.last_used_at ?? null;
  const toolSet = profiles.some((p) => p.path === profile) ? profile : (profiles[0]?.path ?? "default");

  async function download() {
    setDownloading(true);
    try {
      const file = await api.downloadFile(client.downloadUrl("", toolSet));
      saveBlob(file.blob, file.filename ?? "palaia.mcpb");
      onDownloaded();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setDownloading(false);
    }
  }

  async function revoke() {
    setBusy(true);
    const revoked: string[] = [];
    try {
      // The keys that exist now, not the ones this page loaded: every
      // download makes a new one, and each must stop working.
      const live = (await api.listTokens()).filter(
        (t) => t.name === client.name && !t.revoked_at,
      );
      for (const key of live) {
        await api.revokeToken(key.id);
        revoked.push(key.id);
      }
      toast.show(t.revoked(client.name));
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      if (revoked.length > 0) onRevoked(revoked);
      setBusy(false);
      setConfirm(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title={t.connectApp(client.name)}
        description={t.desktopDescription}
        actions={<StatusPill tone={status.tone}>{status.label}</StatusPill>}
      />
      <CardBody className="stack stack--4">
        <p className="t-muted" data-testid="desktop-install-steps">
          {signInActive === null
            ? t.desktopStepsUnknown
            : signInActive
              ? t.desktopStepsSignIn
              : t.desktopStepsKey}
        </p>
        <div className="row row--wrap">
          <Button variant="primary" onClick={download} loading={downloading}>
            {downloading ? (
              t.preparingFile
            ) : (
              <>
                <DownloadIcon className="icon" />
                {t.downloadExtension}
              </>
            )}
          </Button>
        </div>
        {lastUsed ? (
          <p className="t-sm" title={exactTime(lastUsed, locale)}>
            {t.connectedLastRequest(timeAgo(lastUsed, undefined, locale))}
          </p>
        ) : keys.length > 0 ? (
          <p className="t-sm t-muted">
            {t.extensionDownloaded}
          </p>
        ) : null}
        {profiles.length > 1 ? (
          <Disclosure summary={t.advanced}>
            <ToolSetPicker
              id="desktop-toolset"
              profiles={profiles}
              value={toolSet}
              onChange={setProfile}
              appName={client.name}
            />
          </Disclosure>
        ) : null}
      </CardBody>
      {keys.length > 0 ? (
        <CardFoot>
          <Button size="sm" variant="destructive" onClick={() => setConfirm(true)} disabled={busy}>
            {t.revokeAccess}
          </Button>
        </CardFoot>
      ) : null}
      <ConfirmDialog
        open={confirm}
        onCancel={() => setConfirm(false)}
        onConfirm={() => void revoke()}
        title={t.revokeTitle(client.name)}
        confirmLabel={t.revokeAccess}
        destructive
        busy={busy}
      >
        <p>{t.revokeBody(client.name)}</p>
      </ConfirmDialog>
    </Card>
  );
}

/** claude.ai, ChatGPT, Grok: they connect from the internet and sign in with
 * the owner's palaia account, so they need Cloud mode and sign-in for AI
 * apps — said plainly, with the way to turn it on (SPEC-205 #3). */
function CloudAppCard({
  client,
  status,
  mode,
  issuer,
  profiles,
}: {
  client: NotYetClient;
  status: AppStatus;
  mode: HubMode | null;
  issuer: string | null;
  profiles: GatewayProfile[];
}) {
  const toast = useToast();
  const t = useMessages(clientsPageMessages);
  const locale = useLocale();
  const ct = useMessages(clientMessages);
  const [profile, setProfile] = useState(profiles[0]?.path ?? "default");
  const toolSet = profiles.some((p) => p.path === profile) ? profile : (profiles[0]?.path ?? "default");
  const connect = issuer ? client.oauthConnect?.(issuer, toolSet, ct) : undefined;
  const note = clientText(client.planNote, ct);

  return (
    <Card>
      <CardHeader
        title={t.connectApp(client.name)}
        description={clientText(client.subtitle, ct)}
        actions={<StatusPill tone={status.tone}>{status.label}</StatusPill>}
      />
      <CardBody className="stack stack--4">
        {client.id === "chatgpt" ? (
          <div className="stack stack--2">
            <p>{ct.chatgptDesktopHint}</p>
            <div>
              <LinkButton to="/apps?app=codex">{ct.chatgptDesktopLabel}</LinkButton>
            </div>
          </div>
        ) : null}
        {connect ? (
          <>
            {connect.installLink ? (
              <div>
                <AddToClaudeButton href={connect.installLink} />
              </div>
            ) : null}
            <p>{t.pasteAddress(Boolean(connect.installLink), client.name)}</p>
            <div className="snippet snippet--wrap">
              <code>{connect.url}</code>
              <IconButton
                title={t.copy}
                onClick={(e) =>
                  void copyAndTell(toast, connect.url, {
                    copied: t.addressCopied,
                    failed: t.addressCopyFailed,
                    select: nearbyCode(e.currentTarget),
                  }, locale)
                }
              >
                <CopyIcon className="icon" />
              </IconButton>
            </div>
            {/* Issue 734: the address ends in the tool set, not a memory's name. */}
            <p className="t-sm t-muted">{ct.toolSetAddress(toolSet)}</p>
            {profiles.length > 1 ? (
              <Disclosure summary={t.advanced}>
                <ToolSetPicker
                  id={`${client.id}-toolset`}
                  profiles={profiles}
                  value={toolSet}
                  onChange={setProfile}
                  appName={client.name}
                />
              </Disclosure>
            ) : null}
          </>
        ) : mode === "locked" ? (
          <Callout
            tone="warn"
            title={t.needsCloudTitle(client.name)}
            actions={
              <LinkButton to="/settings/access" variant="primary" size="sm">
                {t.setUpCloudMode}
              </LinkButton>
            }
          >
            {t.needsCloudBody(client.name)}
          </Callout>
        ) : (
          <Callout
            tone={mode === null ? "info" : "warn"}
            title={
              mode === null
                ? t.connectsFromInternetTitle(client.name)
                : t.needsSignInTitle(client.name)
            }
            actions={
              <LinkButton to="/settings/access" variant="primary" size="sm">
                {t.openAccess}
              </LinkButton>
            }
          >
            {mode === null ? t.needsBoth : t.needsSignInBody(client.name)}
          </Callout>
        )}
        {note ? <p className="t-sm t-muted">{note}</p> : null}
      </CardBody>
    </Card>
  );
}

export function Clients() {
  const t = useMessages(clientsPageMessages);
  const locale = useLocale();
  const ct = useMessages(clientMessages);
  const [params, setParams] = useSearchParams();
  const [mode, setMode] = useState<HubMode | null>(null);
  // SPEC-205 #3: the address cloud apps sign in through, once Cloud or
  // Public mode has sign-in for AI apps turned on.
  const [issuer, setIssuer] = useState<string | null>(null);
  const [tokens, setTokens] = useState<TokenInfo[] | null>(null);
  const [tokensError, setTokensError] = useState<string | null>(null);
  const [keyStoreMissing, setKeyStoreMissing] = useState(false);
  const [profiles, setProfiles] = useState<GatewayProfile[]>([]);
  const [attempt, setAttempt] = useState(0);
  // Issue 703: apps signed in with the owner's account instead of a key.
  const [signIns, setSignIns] = useState<SignedInApp[]>([]);
  // Issues 1110, 1111: the HTTPS sign-in address ChatGPT desktop can use,
  // private or public; `null` without one, `undefined` until known.
  const [desktopIssuer, setDesktopIssuer] = useState<string | null>();
  // Issue 1059: which extension a download builds (with a key, or signing in).
  const [signInActive, setSignInActive] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .mode()
      .then((status) => {
        if (cancelled) return;
        setMode(status.active_mode);
        const ready =
          (status.active_mode === "cloud" || status.active_mode === "open") &&
          status.oauth_enabled &&
          status.oauth_issuer;
        setIssuer(ready ? status.oauth_issuer : null);
      })
      .catch(() => {
        // Unknown mode: cloud apps say what they need without claiming which
        // mode this palaia is in.
      });
    api
      .listGatewayProfiles()
      .then((list) => {
        if (!cancelled) setProfiles(list);
      })
      .catch(() => {
        // No gateway: every address uses the default tool set.
      });
    api
      .setupStatus()
      .then((setup) => {
        if (cancelled) return;
        setSignInActive(setup.sign_in_active);
        setDesktopIssuer(desktopSignInIssuer(setup));
      })
      .catch(() => {
        // Unknown: the extension's steps cover both kinds.
      });
    api
      .listSignIns()
      .then((list) => {
        if (!cancelled) setSignIns(list);
      })
      .catch(() => {
        // No sign-in server (404), or a passing failure: no app is shown as
        // signed in.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .listTokens()
      .then((list) => {
        if (cancelled) return;
        setTokens(list);
        setTokensError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          // No access key store at all (create_app's opt-in wiring).
          setKeyStoreMissing(true);
          setTokens([]);
        } else {
          setTokensError(describeApiError(err));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  function refreshTokens() {
    api
      .listTokens()
      .then(setTokens)
      .catch(() => {
        // a passing failure: the list stays as it was
      });
  }

  function upsert(info: TokenInfo) {
    setTokens((prev) => [...(prev ?? []).filter((t) => t.id !== info.id), info]);
  }

  // One entry per app and tool set, as the hub lists them.
  function markSignedIn(signIn: SignedInApp) {
    setSignIns((prev) => [
      signIn,
      ...prev.filter(
        (entry) => entry.client_id !== signIn.client_id || entry.profile !== signIn.profile,
      ),
    ]);
  }

  function markSignedOut(clientId: string, profile: string) {
    setSignIns((prev) =>
      prev.filter((entry) => entry.client_id !== clientId || entry.profile !== profile),
    );
  }

  function markRevoked(ids: string[]) {
    const now = new Date().toISOString();
    setTokens((prev) =>
      (prev ?? []).map((t) => (ids.includes(t.id) ? { ...t, revoked_at: t.revoked_at ?? now } : t)),
    );
  }

  function open(id: string) {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("app", id);
      return next;
    });
  }

  function close() {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("app");
        return next;
      },
      { replace: true },
    );
  }

  if (tokensError) {
    return (
      <ErrorState
        title={t.loadErrorTitle}
        details={tokensError}
        onRetry={() => {
          setTokensError(null);
          setAttempt((n) => n + 1);
        }}
      >
        {t.loadErrorBody}
      </ErrorState>
    );
  }

  const cloudReady = issuer !== null;
  const selected = CLIENTS.find((c) => c.id === params.get("app")) ?? null;
  const keysOf = (client: ClientEntry) => liveKeys(tokens ?? [], client.name);
  const statusFor = (client: ClientEntry) => statusOf(client, keysOf(client), mode, cloudReady, signIns, locale);
  const rows = CLIENTS.map((client) => {
    const keys = keysOf(client);
    return { client, keys, status: statusOf(client, keys, mode, cloudReady, signIns, locale) };
  });
  const connectedCount = rows.filter((row) => row.status.lastUsed || row.status.signedInAt).length;
  const inUse = (row: (typeof rows)[number]) => row.keys.length > 0 || row.status.signedInAt !== null;
  const groups = [
    { id: "inUse", title: t.groupInUse, empty: t.emptyInUse, rows: rows.filter(inUse) },
    { id: "available", title: t.groupAvailable, empty: t.emptyAvailable, rows: rows.filter((row) => !inUse(row)) },
  ];
  // Issue 703: an app that can sign in (Claude Code) does so through the
  // public sign-in address, which has to be https.
  const signInIssuer = issuer?.startsWith("https://") ? issuer : null;
  const desktopSelected = selected?.kind === "guided" && selected.desktopSetup;
  const guidedIssuer = desktopSelected && desktopIssuer !== undefined ? desktopIssuer : signInIssuer;
  const needsKeyStore = selected?.kind !== "notYet" && !(desktopSelected && guidedIssuer);
  const selectedStatus = selected ? statusFor(selected) : null;

  return (
    <div className="stack">
      <Card>
        {tokens === null ? (
          <div className="card__body">
            <LoadingState label={t.loading} lines={4} />
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table table--flush apps-table">
              <caption className="apps-table__caption">
                {t.connectedCount(connectedCount, CLIENTS.length)}
              </caption>
              <thead>
                <tr>
                  <th scope="col">{t.colApp}</th>
                  <th scope="col" className="table__secondary">
                    {t.colHow}
                  </th>
                  <th scope="col" className="table__status">
                    {t.colStatus}
                  </th>
                  <th scope="col" className="table__secondary">
                    {t.colLastRequest}
                  </th>
                  <th scope="col">
                    <span className="sr-only">{t.colAction}</span>
                  </th>
                </tr>
              </thead>
              {groups.map((group) => (
                <tbody key={group.id}>
                  <tr className="table__group">
                    <th colSpan={5} scope="rowgroup">
                      {group.title} · {group.rows.length}
                    </th>
                  </tr>
                  {group.rows.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="t-muted">
                        {group.empty}
                      </td>
                    </tr>
                  ) : (
                    group.rows.map(({ client, keys, status }) => {
                      const action = actionLabel(client, keys, status, locale);
                      const state = status.untouched ? (
                        <span className="t-sm t-muted">{t.notConnected}</span>
                      ) : (
                        <StatusPill tone={status.tone}>{status.label}</StatusPill>
                      );
                      return (
                        <tr key={client.id} className={client.id === selected?.id ? "table__row--selected" : undefined}>
                          <th scope="row">
                            <span className="apps-table__app">
                              <span className="monogram" aria-hidden="true">
                                {monogram(client)}
                              </span>
                              <span className="table__name">
                                {client.kind === "guided" && client.desktopSetup ? clientText(client.desktopSetup.label, ct) : clientText(client.name, ct)}
                                {/* On a phone the status shows under the name, so
                                    the row's button always fits. Assistive
                                    technology reads the Status cell instead. */}
                                <span className="table__narrow" aria-hidden="true">
                                  {state}
                                </span>
                              </span>
                            </span>
                          </th>
                          <td className="table__secondary t-muted">{status.how}</td>
                          <td className="table__status">{state}</td>
                          <td className="table__secondary t-meta" title={status.lastUsed ? exactTime(status.lastUsed, locale) : undefined}>
                            {status.lastUsed ? capitalize(timeAgo(status.lastUsed, undefined, locale)) : "–"}
                          </td>
                          <td className="table__action">
                            <Button size="sm" onClick={() => open(client.id)} aria-label={t.rowAction(action, clientText(client.name, ct))}>
                              {action}
                            </Button>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              ))}
            </table>
          </div>
        )}
      </Card>

      {tokens !== null ? (
        <ManagePalaiaCard
          connections={connectionsOf(tokens, signIns, upsert, (signIn) =>
            setSignIns((prev) =>
              prev.map((entry) =>
                entry.client_id === signIn.client_id && entry.profile === signIn.profile
                  ? signIn
                  : entry,
              ),
            ),
          )}
        />
      ) : null}

      <MemoryUseCard />

      {selected && selectedStatus ? (
        <Dialog
          open
          onClose={close}
          size="side"
          holdsEntries={false}
          title={clientText(selected.name, ct)}
          description={selectedStatus.how}
        >
          {/* Issue 734: when this app is the right one, as the setup's cards say it. */}
          <p className="t-muted">{clientText(whenToUse(selected, cloudReady), ct)}</p>
          {/* Claude Code and ChatGPT desktop have their own sign-in in the
              panel below; every other signed-in app is managed here. */}
          {selected.kind === "guided" && (selected.signIn || selected.desktopSetup) ? null : (
            <SignedInList
              signIns={signInsOf(selected, signIns)}
              appName={selected.id === "generic" ? null : selected.name}
              onSignedOut={markSignedOut}
            />
          )}
          {keyStoreMissing && needsKeyStore ? (
            <Callout tone="neutral" title={t.noKeysTitle}>
              {t.noKeysBody(selected.name)}
            </Callout>
          ) : selected.kind === "guided" ? (
            <ConnectPanel
              // Remounted per app: the panel reads its starting state once.
              key={selected.id}
              client={selected}
              signInIssuer={guidedIssuer}
              hasKeyStore={!keyStoreMissing}
              onTokenIssued={upsert}
              onTokenRevoked={markRevoked}
              onSignedIn={markSignedIn}
              onSignedOut={markSignedOut}
            />
          ) : selected.kind === "download" ? (
            <DesktopCard
              key={selected.id}
              client={selected}
              keys={keysOf(selected)}
              status={selectedStatus}
              profiles={profiles}
              signInActive={signInActive}
              onDownloaded={refreshTokens}
              onRevoked={markRevoked}
            />
          ) : (
            <CloudAppCard
              key={selected.id}
              client={selected}
              status={selectedStatus}
              mode={mode}
              issuer={issuer}
              profiles={profiles}
            />
          )}
          {/* A skill is installed in the app, not in palaia, so it is offered
              whether or not the connection is ready yet (SPEC-207). */}
          <SkillPanel clientId={selected.id} clientName={selected.name} />
        </Dialog>
      ) : null}
    </div>
  );
}
