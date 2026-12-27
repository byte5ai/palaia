/**
 * Connecting one AI app that talks to this palaia directly (SPEC-110). Used
 * by AI apps › Apps and by the first-run setup.
 *
 * Issue 703: one screen, one thing to do. The panel shows only the next
 * step for the chosen app, one status line ("Waiting for <app> …", then
 * "Connected"), and keeps everything else — what the app may use, the
 * prompt instead of the command, the access key on its own, replacing or
 * revoking it — under "More options" until the app is connected, when
 * Replace and Revoke come forward.
 *
 * Two ways in:
 * - Sign-in, for an app that can sign in with the owner's palaia account in
 *   the browser (Claude Code or ChatGPT desktop) while this palaia's sign-in
 *   is on (`signInIssuer`). It is offered first, unless the app already has
 *   a key that worked: the paste carries no secret, and the panel is
 *   connected after sign-in for Claude Code or first use for ChatGPT desktop.
 *   palaia cannot see the app drop its sign-in (removing palaia from Claude
 *   Code does not tell it), so a sign-in found on opening says when it
 *   happened and offers both ways on: Connect again (the paste, waiting for
 *   a sign-in newer than that one) and Sign out (revoked on the hub).
 * - An access key, everywhere else and as the fallback: create it, paste
 *   the command that carries it, and the panel is connected once palaia
 *   sees that key in use. The status belongs to the key on screen: after a
 *   replacement it waits for the new key, whatever the old one did.
 *
 * If a live key for this app already exists (matched by name; for ChatGPT
 * desktop also by tool set, issue 1111), the panel finds it on mount: no second key is created because the page was opened
 * again. The key's plaintext lives only in this component's state, for as
 * long as it is mounted; a panel that only *found* an unused key cannot
 * show it again, so it asks the app to try the connection and offers a new
 * key for when it was never set up (issue 318).
 *
 * What the app may use (issue 270): every memory of the chosen tool set, Read
 * and Save, all checked. Untouched, no `scopes` are sent and the server's own
 * default decides. Unchecking a box sends an explicit, narrower list;
 * unchecking everything is blocked, because an empty list is the server's
 * "use the default" and would grant more, not less. The tool set only
 * offers tool sets that exist (report §3.4).
 *
 * Revoke access and Replace access key (report §5.5) use the token routes:
 * revoking takes back every live key of this app; replacing creates a new
 * key with the same tool set and permissions, then revokes the old ones.
 *
 * Its texts are in `ConnectPanel.messages.ts` and the app's in
 * `lib/clients.messages.ts` (issue 704).
 */
import { useEffect, useMemo, useState } from "react";

import "../routes/apps.css";

import type { CreatedToken, GatewayProfile, SignedInApp, TokenInfo } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { type GuidedClient, mcpAddress, requestSinceSignIn, signInAddress } from "../lib/clients";
import { clientMessages, clientText } from "../lib/clients.messages";
import { nearbyCode } from "../lib/clipboard";
import { describeApiError } from "../lib/errors";
import { exactTime, timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { nextPollDelay, POLL_INITIAL_MS } from "../lib/polling";
import { useCopy } from "../lib/useCopy";
import { CheckIcon, CopyIcon } from "../shell/icons";
import { Button, IconButton } from "./Button";
import { buttonClass } from "./buttonClass";
import { Card, CardBody, CardFoot, CardHeader } from "./Card";
import { connectPanelMessages } from "./ConnectPanel.messages";
import { ConfirmDialog } from "./Dialog";
import { Disclosure } from "./Disclosure";
import { Waiting } from "./Skeleton";
import { StatusPill } from "./StatusPill";
import { Tabs } from "./Tabs";
import { useToast } from "./Toast";

type DesktopTab = "native" | "file" | "command";
type Way = "signIn" | "key";
type Confirm = "revoke" | "replace" | "signOut";

/**
 * Choose a tool set — only ones that exist. Shown wherever an app's
 * address is built (the connect panel, the Claude Desktop download, the
 * address for a cloud app).
 */
export function ToolSetPicker({
  id,
  profiles,
  value,
  onChange,
  appName,
  disabled = false,
}: {
  id: string;
  profiles: GatewayProfile[];
  value: string;
  onChange: (path: string) => void;
  appName: string;
  disabled?: boolean;
}) {
  const t = useMessages(connectPanelMessages);
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {t.toolSet}
      </label>
      <select
        id={id}
        className="input input--short"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        {profiles.map((p) => (
          <option key={p.path} value={p.path}>
            {t.toolSetOption(p.label ?? p.path, p.tool_count)}
          </option>
        ))}
      </select>
      <span className="field__hint">{t.toolSetHint(appName)}</span>
    </div>
  );
}

function StepNumber({ n }: { n: number }) {
  return <span className="numstep__num numstep__num--on">{n}</span>;
}

/** The one status line: waiting for the app, or connected since when. */
function StatusLine({
  connectedAt,
  waitingFor,
  describe,
}: {
  /** When the app connected (its last request, or its sign-in); `null` while waiting. */
  connectedAt: string | null;
  waitingFor: string;
  describe: (ago: string) => string;
}) {
  const t = useMessages(connectPanelMessages);
  const locale = useLocale();
  if (!connectedAt) {
    return (
      <p className="connect-status">
        <Waiting>{waitingFor}</Waiting>
      </p>
    );
  }
  return (
    <p className="connect-status" role="status" title={exactTime(connectedAt, locale)}>
      <StatusPill tone="ok">
        <CheckIcon className="icon--sm" />
        {t.connected}
      </StatusPill>
      <span className="t-sm">{describe(timeAgo(connectedAt, undefined, locale))}</span>
    </p>
  );
}

export function ConnectPanel({
  client,
  defaultProfile = "default",
  signInIssuer = null,
  hasKeyStore = true,
  onTokenIssued,
  onTokenRevoked,
  onSignedIn,
  onSignedOut,
}: {
  client: GuidedClient;
  defaultProfile?: string;
  /** Issue 703: this palaia's public sign-in address while sign-in for AI
   * apps is on (https only), so an app that can sign in is offered that
   * first. `null`: access keys only. */
  signInIssuer?: string | null;
  hasKeyStore?: boolean;
  /** Called once an access key for this app is known — freshly created,
   * found already existing on mount, or seen in use — so a parent showing
   * its own list of apps can update its status without a separate fetch. */
  onTokenIssued?: (info: TokenInfo) => void;
  /** Called with the ids of the keys this panel revoked (Revoke access, or
   * the old key after Replace access key). */
  onTokenRevoked?: (ids: string[]) => void;
  /** Called once the app is seen signed in (the sign-in way). */
  onSignedIn?: (signIn: SignedInApp) => void;
  /** Called once the app was signed out of a tool set here. */
  onSignedOut?: (clientId: string, profile: string) => void;
}) {
  const toast = useToast();
  const t = useMessages(connectPanelMessages);
  const ct = useMessages(clientMessages);
  const locale = useLocale();
  // The app's name as the person reads it; `client.name` stays the key's name.
  const app = clientText(client.name, ct);
  const [profileChoice, setProfileChoice] = useState(defaultProfile);
  const [issuing, setIssuing] = useState(false);
  const [plaintext, setPlaintext] = useState<string | null>(null);
  const [token, setToken] = useState<TokenInfo | null>(null);
  const desktop = client.desktopSetup;
  const [desktopTab, setDesktopTab] = useState<DesktopTab>("native");
  const [error, setError] = useState<string | null>(null);
  const [profiles, setProfiles] = useState<GatewayProfile[] | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [busy, setBusy] = useState(false);
  // Every box a person explicitly *un*checked, as `memory:read` /
  // `memory:write`. Absence means checked — so a memory this panel never
  // rendered a box for never ends up narrower by accident.
  const [unchecked, setUnchecked] = useState<Set<string>>(new Set());
  // SPEC-703: never ticked by default; only the owner's click grants it.
  const [managePalaia, setManagePalaia] = useState(false);
  const [wayChoice, setWayChoice] = useState<Way | null>(null);
  const [signIn, setSignIn] = useState<SignedInApp | null>(null);
  // "Connect again": the sign-in shown until then is not the new one, so
  // only a sign-in after it counts (issue 703, as a new key after Replace).
  const [signedInBefore, setSignedInBefore] = useState<string | null>(null);

  // The tool sets and the memories each one includes, for the picker.
  useEffect(() => {
    let cancelled = false;
    api
      .listGatewayProfiles()
      .then((list) => {
        if (!cancelled) setProfiles(list);
      })
      .catch(() => {
        // No gateway attached: no picker; creating a key works as before.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Only a tool set that exists: when the suggested one is not among them,
  // the first one that is.
  const toolSet =
    profiles && profiles.length > 0 && !profiles.some((p) => p.path === profileChoice)
      ? profiles[0]!.path
      : profileChoice;
  const targetProfile = profiles?.find((candidate) => candidate.path === toolSet) ?? null;
  const memories = targetProfile?.vaults ?? [];
  const canPickToolSet = (profiles?.length ?? 0) > 1 && targetProfile !== null;

  // A different tool set has different memories: what was unchecked for the
  // previous one must not narrow the next (reset during render, as React's
  // docs recommend for "reset state when a value changes").
  const [previousChoice, setPreviousChoice] = useState(toolSet);
  if (toolSet !== previousChoice) {
    setPreviousChoice(toolSet);
    if (desktop) {
      setToken(null);
      setPlaintext(null);
      setManagePalaia(false);
      setDesktopTab("native");
    }
    setUnchecked(new Set());
    setSignIn(null);
    setSignedInBefore(null);
  }

  // A desktop sign-in can switch tool sets before falling back to a key.
  // Never reuse another tool set's key or its connection status.
  const keyProfile = desktop ? toolSet : null;
  const [checkedProfile, setCheckedProfile] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    api
      .listTokens()
      .then((tokens) => {
        if (cancelled) return;
        const mine = tokens.find((key) =>
          key.name === client.name && !key.revoked_at && (!keyProfile || key.profile === keyProfile)
        );
        if (mine) {
          setToken(mine);
          onTokenIssued?.(mine);
        }
      })
      .catch(() => {
        // No key store, or a passing failure: start at the first step.
      })
      .finally(() => {
        if (!cancelled) setCheckedProfile(keyProfile);
      });
    return () => {
      cancelled = true;
    };
    // Ignore changes to the parent callback identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client.name, keyProfile]);

  function isChecked(memory: string, permission: "read" | "write"): boolean {
    return !unchecked.has(`${memory}:${permission}`);
  }

  function toggle(memory: string, permission: "read" | "write", checked: boolean) {
    setUnchecked((prev) => {
      const next = new Set(prev);
      const id = `${memory}:${permission}`;
      if (checked) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const pickerTouched = unchecked.size > 0;
  const explicitScopes = pickerTouched
    ? memories.flatMap((key) => {
        const scopes: string[] = [];
        if (isChecked(key, "read")) scopes.push(`vault:${key}:read`);
        if (isChecked(key, "write")) scopes.push(`vault:${key}:write`);
        return scopes;
      })
    : [];
  const wouldGrantNothing = pickerTouched && explicitScopes.length === 0;

  // Sign-in first where the app and this palaia both can; a key the app
  // already used keeps the panel on the key, unless the person switches. A
  // key that never worked does not: the sign-in needs none.
  const signInSetup = client.signIn;
  const signInClientId = signInIssuer ? (desktop?.clientId ?? signInSetup?.clientId) : null;
  const way: Way = signInClientId
    ? (wayChoice ?? (token?.last_used_at ? "key" : "signIn"))
    : "key";
  const addressForSignIn = desktop ? mcpAddress : signInAddress;
  const signInUrl = signInClientId && signInIssuer ? addressForSignIn(signInIssuer, toolSet) : null;

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const profile = token?.profile ?? toolSet;
  const keyUsedAt = token?.last_used_at ?? null;
  const snippetToken = plaintext ?? undefined;
  const command = client.command(origin, profile, snippetToken);
  const canWrite = !token?.scopes.length || token.scopes.some((scope) => scope.endsWith(":write"));
  const canRead = !token?.scopes.length || token.scopes.some((scope) => scope.endsWith(":read"));
  const prompt = desktop && !canWrite
    ? ct.readCheck
    : desktop && !canRead
      ? ct.saveCheck
      : client.prompt(origin, profile, snippetToken, ct);
  const configFile = client.configFile?.(origin, profile, snippetToken);
  const configFileHref = useMemo(
    () =>
      configFile && !desktop
        ? URL.createObjectURL(new Blob([configFile.content], { type: configFile.mimeType }))
        : null,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [configFile?.content, configFile?.mimeType, desktop],
  );
  useEffect(() => {
    return () => {
      if (configFileHref) URL.revokeObjectURL(configFileHref);
    };
  }, [configFileHref]);

  async function createKey() {
    setWayChoice("key");
    setIssuing(true);
    setError(null);
    try {
      // No `scopes` unless the picker was touched: the server's default
      // ("everything this tool set includes") decides the untouched case.
      const body =
        pickerTouched && explicitScopes.length > 0
          ? { name: client.name, profile: toolSet, scopes: explicitScopes }
          : { name: client.name, profile: toolSet };
      const result: CreatedToken = await api.createToken(
        managePalaia ? { ...body, manage_palaia: true } : body,
      );
      setToken(result.info);
      setPlaintext(result.token);
      onTokenIssued?.(result.info);
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setIssuing(false);
    }
  }

  /** Keys managed by this panel, excluding a newly issued replacement. */
  async function liveKeysOfThisApp(keep?: string): Promise<string[]> {
    const all = await api.listTokens();
    return all
      .filter((key) =>
        key.name === client.name && !key.revoked_at && key.id !== keep &&
        (!keyProfile || key.profile === keyProfile)
      )
      .map((key) => key.id);
  }

  async function revokeAccess() {
    setBusy(true);
    setError(null);
    try {
      const ids = await liveKeysOfThisApp();
      if (token && !ids.includes(token.id)) ids.push(token.id);
      for (const id of ids) await api.revokeToken(id);
      setToken(null);
      setPlaintext(null);
      onTokenRevoked?.(ids);
      toast.show(t.revoked(app));
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  async function replaceKey() {
    if (!token) return;
    setBusy(true);
    setError(null);
    let result: CreatedToken;
    try {
      result = await api.createToken(
        token.scopes.length > 0
          ? { name: client.name, profile: token.profile, scopes: token.scopes }
          : { name: client.name, profile: token.profile },
      );
    } catch (err) {
      setError(describeApiError(err, locale));
      setBusy(false);
      setConfirm(null);
      return;
    }
    // The new key works from here on, and this answer is the only place its
    // plaintext exists: show it before anything else can fail. It has not
    // been used yet, so the status waits for it (issue 703: the old key's
    // last request said "Connected" while the new one never arrived).
    // Stay on the key: unused as it is, it would give way to the sign-in.
    setWayChoice("key");
    setToken(result.info);
    setPlaintext(result.token);
    setDesktopTab("native");
    onTokenIssued?.(result.info);
    const revoked: string[] = [];
    try {
      const old = await liveKeysOfThisApp(result.info.id);
      for (const id of old) {
        await api.revokeToken(id);
        revoked.push(id);
      }
      toast.show(desktop ? t.replacedDesktop : t.replaced);
    } catch (err) {
      setError(t.replacedOldMayWork(describeApiError(err, locale)));
    } finally {
      if (revoked.length > 0) onTokenRevoked?.(revoked);
      setBusy(false);
      setConfirm(null);
    }
  }

  // Watch for the key on screen to be used (no reload). Backs off
  // 3 s → … → 30 s (issue 384). Only this key counts: another key of the
  // same app, used or not, never makes this one "Connected".
  const tokenId = token?.id ?? null;
  useEffect(() => {
    if (way !== "key" || !tokenId || keyUsedAt) return;
    let cancelled = false;
    let delay = POLL_INITIAL_MS;
    let timer = 0;
    const tick = () => {
      api
        .listTokens()
        .then((tokens) => {
          const mine = tokens.find((key) => key.id === tokenId);
          if (!cancelled && mine?.last_used_at) {
            setToken(mine);
            onTokenIssued?.(mine);
          }
        })
        .catch(() => {
          // a passing failure: the next tick tries again
        })
        .finally(() => {
          if (cancelled) return;
          delay = nextPollDelay(delay);
          timer = window.setTimeout(tick, delay);
        });
    };
    timer = window.setTimeout(tick, delay);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [way, tokenId, keyUsedAt]);

  // The sign-in way: look now and then until the app has signed in for
  // this tool set (after `signedInBefore`, on Connect again). A palaia
  // without a sign-in server answers 404 — nothing can sign in there, so
  // stop asking.
  // Desktop authorization can finish before the first authenticated MCP request.
  const lastRequest = signIn ? requestSinceSignIn(signIn) : null;
  const signedIn = signIn !== null && (!desktop || Boolean(lastRequest));
  useEffect(() => {
    if (way !== "signIn" || !signInClientId || signedIn) return;
    const after = signedInBefore ? Date.parse(signedInBefore) : null;
    let cancelled = false;
    let delay = POLL_INITIAL_MS;
    let timer = 0;
    const look = () => {
      api
        .listSignIns()
        .then((list) => {
          if (cancelled) return;
          const mine = list.find(
            (entry) =>
              entry.client_id === signInClientId &&
              entry.profile === toolSet &&
              (after === null || Date.parse(entry.signed_in_at) > after),
          );
          if (mine) {
            setSignIn(mine);
            onSignedIn?.(mine);
          }
          if (!mine || (desktop && !requestSinceSignIn(mine))) schedule();
        })
        .catch((err: unknown) => {
          if (cancelled || (err instanceof ApiError && err.status === 404)) return;
          schedule();
        });
    };
    const schedule = () => {
      timer = window.setTimeout(look, delay);
      delay = nextPollDelay(delay);
    };
    look();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [way, signInClientId, signedIn, toolSet, signedInBefore, desktop]);

  function connectAgain() {
    if (!signIn) return;
    setSignedInBefore(signIn.signed_in_at);
    setSignIn(null);
  }

  async function signOut() {
    if (!signInClientId) return;
    setBusy(true);
    setError(null);
    try {
      await api.revokeSignIn(signInClientId, toolSet);
      setSignIn(null);
      setSignedInBefore(null);
      onSignedOut?.(signInClientId, toolSet);
      toast.show(t.signedOut(app));
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  // Works on the plain-HTTP dashboard too, where `navigator.clipboard` is
  // missing (issue 703): see lib/clipboard.ts.
  const copyAndSay = useCopy();
  function copy(text: string, what: string, button: Element) {
    void copyAndSay(text, {
      copied: t.copied(what),
      failed: t.copyFailed,
      select: nearbyCode(button),
    });
  }

  const idPrefix = `connect-${client.id}`;
  const terminalHint = client.terminalHint ? clientText(client.terminalHint, ct) : null;
  const earlierSetup = client.earlierSetupHint ? (
    <p className="t-sm t-muted">{clientText(client.earlierSetupHint, ct)}</p>
  ) : null;

  function snippet(text: string, what: string) {
    return (
      <div className="snippet snippet--wrap">
        <code>{text}</code>
        <IconButton title={t.copy} onClick={(e) => copy(text, what, e.currentTarget)}>
          <CopyIcon className="icon" />
        </IconButton>
      </div>
    );
  }

  function promptBlock(text: string) {
    return (
      <div className="stack stack--2">
        <p className="connect-step__title">{t.letAppSetUp(app)}</p>
        <div className="snippet snippet--block">
          <code>{text}</code>
        </div>
        <div className="row row--wrap">
          <IconButton title={t.copyPrompt} onClick={(e) => copy(text, t.prompt, e.currentTarget)}>
            <CopyIcon className="icon" />
          </IconButton>
          <span className="t-sm t-muted">{t.pasteIntoChat(app)}</span>
        </div>
      </div>
    );
  }

  const toolSetPicker =
    canPickToolSet && profiles ? (
      <ToolSetPicker
        id={`${idPrefix}-toolset`}
        profiles={profiles}
        value={toolSet}
        onChange={setProfileChoice}
        disabled={issuing || busy}
        appName={app}
      />
    ) : null;

  const errorLine = error ? (
    <p className="field__error" role="alert">
      {error}
    </p>
  ) : null;

  const dialogs = (
    <>
      <ConfirmDialog
        open={confirm === "revoke"}
        onCancel={() => setConfirm(null)}
        onConfirm={() => void revokeAccess()}
        title={t.revokeTitle(app)}
        confirmLabel={t.revokeAccess}
        destructive
        busy={busy}
      >
        <p>{t.revokeBody(app)}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === "replace"}
        onCancel={() => setConfirm(null)}
        onConfirm={() => void replaceKey()}
        title={t.replaceTitle(app)}
        confirmLabel={t.replaceKey}
        busy={busy}
      >
        <p>{desktop ? t.desktopReplace : t.replaceBody(app)}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === "signOut"}
        onCancel={() => setConfirm(null)}
        onConfirm={() => void signOut()}
        title={t.signOutTitle(app)}
        confirmLabel={t.signOut}
        destructive
        busy={busy}
      >
        <p>{desktop ? t.desktopSignOut : t.signOutBody(app)}</p>
      </ConfirmDialog>
    </>
  );

  const title = t.title(desktop ? clientText(desktop.label, ct) : app);

  function desktopInstructions(address: string, key?: string) {
    return (
      <div className="stack stack--3">
        <div>
          <a className={buttonClass({ variant: "primary" })} href="codex://settings" rel="noreferrer">
            {t.openSettings}
          </a>
        </div>
        <p>{t.desktopAdd}</p>
        {snippet(address, "URL")}
        {key ? (
          <>
            <p>{t.desktopHeader}</p>
            {snippet(`Bearer ${key}`, "Authorization")}
            <p className="t-sm t-muted">{t.keepKeyLocal}</p>
          </>
        ) : null}
        <p>{key ? t.desktopSave : t.desktopAuthenticate}</p>
        <p className="t-sm t-muted">{t.desktopHelp}</p>
      </div>
    );
  }

  if (desktop && way === "signIn" && signInUrl) {
    return (
      <Card>
        <CardHeader title={title} description={t.signInIntro(app)} />
        <CardBody className="stack stack--3">
          {toolSetPicker}
          {!signedIn ? desktopInstructions(signInUrl) : null}
          <StatusLine
            connectedAt={lastRequest}
            waitingFor={t.waitingFor(app)}
            describe={t.lastRequest}
          />
          <p className="t-sm t-muted">{t.desktopTestThen}</p>
          {snippet(ct.writeCheck, t.testPrompt)}
          <Disclosure summary={t.desktopReadOnly}>{snippet(ct.readCheck, t.testPrompt)}</Disclosure>
          {errorLine}
          {hasKeyStore ? (
            <Disclosure summary={t.more}>
              <p className="t-sm t-muted">{t.keyInsteadHint}</p>
              <Button size="sm" onClick={() => setWayChoice("key")}>{t.useKeyInstead}</Button>
            </Disclosure>
          ) : null}
        </CardBody>
        {signIn ? (
          <CardFoot>
            <Button size="sm" onClick={connectAgain} disabled={busy}>{t.connectAgain}</Button>
            <Button size="sm" variant="destructive" onClick={() => setConfirm("signOut")} disabled={busy}>
              {t.signOut}
            </Button>
          </CardFoot>
        ) : null}
        {dialogs}
      </Card>
    );
  }

  // ---- The sign-in way ---------------------------------------------------
  if (way === "signIn" && signInSetup && signInUrl) {
    const signInCommand = signInSetup.command(signInUrl);
    const more = (
      <Disclosure summary={t.more}>
        <div className="stack stack--4">
          {earlierSetup}
          {promptBlock(signInSetup.prompt(signInUrl, ct))}
          {toolSetPicker}
          <div className="stack stack--2">
            <p className="t-sm t-muted">{t.keyInsteadHint}</p>
            <div>
              <Button size="sm" onClick={() => setWayChoice("key")}>
                {t.useKeyInstead}
              </Button>
            </div>
          </div>
        </div>
      </Disclosure>
    );
    return (
      <Card>
        <CardHeader title={title} description={t.signInIntro(app)} />
        {signIn ? (
          <>
            <CardBody className="stack stack--3">
              <StatusLine
                connectedAt={signIn.signed_in_at}
                waitingFor={t.waitingFor(app)}
                describe={t.signedInAgo}
              />
              <p className="t-sm t-muted">{t.askIt(app)}</p>
              <p className="t-sm t-muted">{t.connectAgainHint(app)}</p>
              {errorLine}
              {more}
            </CardBody>
            <CardFoot>
              <Button size="sm" onClick={connectAgain} disabled={busy}>
                {t.connectAgain}
              </Button>
              <Button
                size="sm"
                variant="destructive"
                onClick={() => setConfirm("signOut")}
                disabled={busy}
              >
                {t.signOut}
              </Button>
            </CardFoot>
          </>
        ) : (
          <div className="connect-step">
            <StepNumber n={1} />
            <div className="connect-step__body">
              <p className="connect-step__title">{t.pasteInTerminal}</p>
              {snippet(signInCommand, t.command)}
              <p className="t-sm t-muted">{t.signInNext}</p>
              {terminalHint ? <p className="t-sm t-muted">{terminalHint}</p> : null}
              <StatusLine connectedAt={null} waitingFor={t.waitingFor(app)} describe={t.signedInAgo} />
              {errorLine}
              {more}
            </div>
          </div>
        )}
        {dialogs}
      </Card>
    );
  }

  // ---- The access-key way ------------------------------------------------
  const keyLine = plaintext ? (
    <div className="stack stack--2">
      <div className="keyline">
        <span className="t-sm t-muted">{t.keyShownOnce}</span>
        <code>{plaintext}</code>
        <IconButton title={t.copy} onClick={(e) => copy(plaintext, t.accessKey, e.currentTarget)}>
          <CopyIcon className="icon" />
        </IconButton>
      </div>
      <p className="t-sm t-muted">{desktop ? t.keepKeyLocal : t.keyInCommand}</p>
    </div>
  ) : null;
  const keyButtons = (
    <div className="row row--wrap">
      <Button size="sm" onClick={() => setConfirm("replace")} disabled={busy}>
        {t.replaceKey}
      </Button>
      <Button size="sm" variant="destructive" onClick={() => setConfirm("revoke")} disabled={busy}>
        {t.revokeAccess}
      </Button>
    </div>
  );
  const signInInstead = signInClientId ? (
    <div className="stack stack--2">
      <p className="t-sm t-muted">{t.signInInsteadHint(app)}</p>
      <div>
        <Button size="sm" onClick={() => setWayChoice("signIn")}>
          {t.useSignInInstead}
        </Button>
      </div>
    </div>
  ) : null;

  // Step 1: no key yet.
  if (!token) {
    return (
      <Card>
        <CardHeader title={title} description={desktop ? t.introDesktop : undefined} />
        <div className="connect-step">
          <StepNumber n={1} />
          <div className="connect-step__body">
            <p className="connect-step__title">{t.createKeyTitle(app)}</p>
            <p className="t-sm t-muted">{desktop ? t.keepKeyLocal : t.createKeyHint}</p>
            <div className="row row--wrap">
              <Button
                variant="primary"
                onClick={createKey}
                loading={issuing}
                disabled={wouldGrantNothing || keyProfile !== checkedProfile}
              >
                {issuing ? t.creatingKey : t.createKey}
              </Button>
            </div>
            {wouldGrantNothing ? (
              <p className="field__error" role="alert">
                {t.selectOne}
              </p>
            ) : null}
            {errorLine}
            <Disclosure summary={t.more} defaultOpen={wouldGrantNothing}>
              <div className="stack stack--4">
                <div className="stack stack--2">
                  <p className="connect-step__title">{t.chooseWhat(app)}</p>
                  {memories.length > 0 ? (
                    <>
                      <div className="permgrid" role="group" aria-label={t.chooseWhat(app)}>
                        <span className="permgrid__head">{t.memory}</span>
                        <span className="permgrid__head">{t.read}</span>
                        <span className="permgrid__head">{t.save}</span>
                        {memories.map((memory) => (
                          <PermissionRow
                            key={memory}
                            memory={memory}
                            read={isChecked(memory, "read")}
                            save={isChecked(memory, "write")}
                            onToggle={toggle}
                          />
                        ))}
                      </div>
                      <p className="field__hint">{t.uncheckSave}</p>
                    </>
                  ) : profiles !== null && targetProfile ? (
                    <p className="t-sm t-muted">{t.noMemoryYet}</p>
                  ) : (
                    <p className="t-sm t-muted">{t.everyMemory}</p>
                  )}
                </div>
                <label className="checkrow">
                  <input
                    type="checkbox"
                    checked={managePalaia}
                    onChange={(event) => setManagePalaia(event.target.checked)}
                  />
                  <span className="stack stack--1">
                    <span>{t.managePalaia(app)}</span>
                    <span className="field__hint">{t.managePalaiaHint}</span>
                  </span>
                </label>
                {toolSetPicker}
                {signInInstead}
              </div>
            </Disclosure>
          </div>
        </div>
        {dialogs}
      </Card>
    );
  }

  // Connected: the key on screen was used.
  if (keyUsedAt) {
    return (
      <Card>
        <CardHeader title={title} />
        <CardBody className="stack stack--3">
          {desktop ? toolSetPicker : null}
          <StatusLine connectedAt={keyUsedAt} waitingFor={t.waitingFor(app)} describe={t.lastRequest} />
          {desktop ? (
            <>
              <p className="t-sm t-muted">{t.desktopTestThen}</p>
              {snippet(prompt, t.testPrompt)}
            </>
          ) : (
            <p className="t-sm t-muted">{t.askIt(app)}</p>
          )}
          {errorLine}
          {signInInstead ? <Disclosure summary={t.more}>{signInInstead}</Disclosure> : null}
        </CardBody>
        <CardFoot>
          <Button size="sm" onClick={() => setConfirm("replace")} disabled={busy}>
            {t.replaceKey}
          </Button>
          <Button size="sm" variant="destructive" onClick={() => setConfirm("revoke")} disabled={busy}>
            {t.revokeAccess}
          </Button>
        </CardFoot>
        {dialogs}
      </Card>
    );
  }

  // A key palaia can no longer show, not used yet. Set up already, the app
  // only has to make its first request; if not, a new key is the way on.
  if (!plaintext) {
    return (
      <Card>
        <CardHeader title={title} />
        <div className="connect-step">
          <StepNumber n={2} />
          <div className="connect-step__body">
            {desktop ? toolSetPicker : null}
            <p className="connect-step__title">{t.alreadySetUp(app)}</p>
            {desktop ? snippet(prompt, t.testPrompt) : <p className="t-sm t-muted">{t.askIt(app)}</p>}
            <p className="t-sm t-muted">{desktop ? t.desktopReplaceToContinue : t.replaceToContinue}</p>
            <div className="row row--wrap">
              <Button onClick={() => setConfirm("replace")} disabled={busy}>
                {t.replaceKey}
              </Button>
            </div>
            {errorLine}
            <StatusLine connectedAt={null} waitingFor={t.waitingFor(app)} describe={t.lastRequest} />
            <Disclosure summary={t.more}>
              <div className="stack stack--4">
                <div className="row row--wrap">
                  <Button size="sm" variant="destructive" onClick={() => setConfirm("revoke")} disabled={busy}>
                    {t.revokeAccess}
                  </Button>
                </div>
                {signInInstead}
              </div>
            </Disclosure>
          </div>
        </div>
        {dialogs}
      </Card>
    );
  }

  // Step 2: the key was just created (or replaced) — paste it in.
  const desktopTabs: { id: DesktopTab; label: string }[] = [
    { id: "native", label: t.desktopSettingsTab },
    { id: "file", label: t.desktopFile },
    { id: "command", label: t.codexCliTab },
  ];
  return (
    <Card>
      <CardHeader title={title} />
      <div className="connect-step">
        <StepNumber n={2} />
        <div className="connect-step__body">
          {desktop ? (
            <>
              <p className="connect-step__title">{t.setUp}</p>
              <Tabs
                label={t.howToConnect(app)}
                items={desktopTabs}
                value={desktopTab}
                onChange={setDesktopTab}
                idPrefix={idPrefix}
              />
              <div
                role="tabpanel"
                id={`${idPrefix}-${desktopTab}-panel`}
                aria-labelledby={`${idPrefix}-${desktopTab}`}
                className="stack stack--3"
              >
                {desktopTab === "native" ? (
                  desktopInstructions(mcpAddress(origin, profile), plaintext)
                ) : desktopTab === "file" && configFile ? (
                  <>
                    <ol className="numbered">
                      {clientText(desktop.steps, ct).map((step) => (
                        <li key={step}>{step}</li>
                      ))}
                    </ol>
                    <div className="snippet snippet--block">
                      <code>{configFile.content}</code>
                    </div>
                    <div>
                      <IconButton
                        title={t.copySettings}
                        onClick={(e) => copy(configFile.content, t.settings, e.currentTarget)}
                      >
                        <CopyIcon className="icon" />
                      </IconButton>
                    </div>
                  </>
                ) : (
                  <>
                    {snippet(command, t.command)}
                    {terminalHint ? <p className="t-sm t-muted">{terminalHint}</p> : null}
                  </>
                )}
              </div>
              <p className="t-sm t-muted">{t.desktopTestThen}</p>
              {snippet(prompt, t.testPrompt)}
            </>
          ) : (
            <>
              <p className="connect-step__title">
                {terminalHint ? t.pasteInTerminal : t.pasteInto(app)}
              </p>
              {snippet(command, t.command)}
              {terminalHint ? <p className="t-sm t-muted">{terminalHint}</p> : null}
            </>
          )}
          <StatusLine connectedAt={null} waitingFor={t.waitingFor(app)} describe={t.lastRequest} />
          {errorLine}
          <Disclosure summary={t.more}>
            <div className="stack stack--4">
              {earlierSetup}
              {!desktop ? promptBlock(prompt) : null}
              {!desktop && configFile && configFileHref ? (
                <div className="row row--wrap">
                  <a className="btn btn--sm" href={configFileHref} download={configFile.filename}>
                    {t.download(configFile.filename)}
                  </a>
                  <span className="t-sm t-muted">
                    {configFile.target ? ct.replacesFile(configFile.target) : t.saveWhere(app)}
                  </span>
                </div>
              ) : null}
              {signInInstead}
              {keyLine}
              {keyButtons}
            </div>
          </Disclosure>
        </div>
      </div>
      {dialogs}
    </Card>
  );
}

function PermissionRow({
  memory,
  read,
  save,
  onToggle,
}: {
  memory: string;
  read: boolean;
  save: boolean;
  onToggle: (memory: string, permission: "read" | "write", checked: boolean) => void;
}) {
  const t = useMessages(connectPanelMessages);
  return (
    <>
      <span className="permgrid__name">{memory}</span>
      <span className="permgrid__cell">
        <input
          type="checkbox"
          aria-label={t.readMemory(memory)}
          checked={read}
          onChange={(event) => onToggle(memory, "read", event.target.checked)}
        />
      </span>
      <span className="permgrid__cell">
        <input
          type="checkbox"
          aria-label={t.saveToMemory(memory)}
          checked={save}
          onChange={(event) => onToggle(memory, "write", event.target.checked)}
        />
      </span>
    </>
  );
}
