/**
 * Connecting one AI app that talks to this palaia directly (SPEC-110): choose
 * what it may use, create its access key, paste one thing into the app, and
 * watch for its first request — no reload. Used by AI apps › Apps and by
 * the first-run setup.
 *
 * If a live access key for this app already exists (matched by name), the
 * panel finds it on mount and starts at "paste": no second key is created
 * because the page was opened again. The key's plaintext lives only in this
 * component's state, for as long as it is mounted; a panel that only *found*
 * a key cannot know it, so its snippets show the placeholder and the copy
 * says how to get a new key (issue 318).
 *
 * What the app may use (issue 270): every memory of the chosen tool set, Read
 * and Save, all checked. Untouched, no `scopes` are sent and the server's own
 * default decides — the same request as before the picker existed. Unchecking
 * a box sends an explicit, narrower list; unchecking everything is blocked,
 * because an empty list is the server's "use the default" and would grant
 * more, not less. The tool set itself is under Advanced and only offers tool
 * sets that exist — a free-text name used to create keys for a tool set
 * nobody had made (report §3.4).
 *
 * Revoke access and Replace access key (report §5.5) use the existing token
 * routes: revoking takes back every live key of this app; replacing creates
 * a new key with the same tool set and permissions, then revokes the old one.
 *
 * Its texts are in `ConnectPanel.messages.ts` and the app's in
 * `lib/clients.messages.ts` (issue 704): German inside the German setup,
 * English on pages that have not adopted `lib/i18n.ts` yet.
 */
import { useEffect, useMemo, useState } from "react";

import "../routes/apps.css";

import type { CreatedToken, GatewayProfile, TokenInfo } from "../lib/api/client";
import { api } from "../lib/api/client";
import { type GuidedClient } from "../lib/clients";
import { clientMessages, clientText } from "../lib/clients.messages";
import { nearbyCode } from "../lib/clipboard";
import { describeApiError } from "../lib/errors";
import { exactTime, timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { nextPollDelay, POLL_INITIAL_MS } from "../lib/polling";
import { useCopy } from "../lib/useCopy";
import { CheckIcon, CopyIcon } from "../shell/icons";
import { Button } from "./Button";
import { Card, CardFoot, CardHeader } from "./Card";
import { connectPanelMessages } from "./ConnectPanel.messages";
import { ConfirmDialog } from "./Dialog";
import { Disclosure } from "./Disclosure";
import { Waiting } from "./Skeleton";
import { StatusPill } from "./StatusPill";
import { Tabs } from "./Tabs";
import { useToast } from "./Toast";

type SnippetTab = "command" | "prompt" | "file";

/**
 * Choose a tool set — only ones that exist. Shown under "Advanced"
 * wherever an app's address is built (the connect panel, the Claude Desktop
 * download, the address for a cloud app).
 */
export function ToolSetPicker({
  id,
  profiles,
  value,
  onChange,
  appName,
}: {
  id: string;
  profiles: GatewayProfile[];
  value: string;
  onChange: (path: string) => void;
  appName: string;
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

function StepNumber({ n, done }: { n: number; done: boolean }) {
  return (
    <span className={["numstep__num", done ? "numstep__num--done" : "numstep__num--on"].join(" ")}>
      {done ? <CheckIcon className="icon--sm" /> : n}
    </span>
  );
}

export function ConnectPanel({
  client,
  defaultProfile = "default",
  onTokenIssued,
  onTokenRevoked,
}: {
  client: GuidedClient;
  defaultProfile?: string;
  /** Called once an access key for this app is known — freshly created, or
   * found already existing on mount — so a parent showing its own list of
   * apps can update its status without a separate fetch. */
  onTokenIssued?: (info: TokenInfo) => void;
  /** Called with the ids of the keys this panel revoked (Revoke access, or
   * the old key after Replace access key). */
  onTokenRevoked?: (ids: string[]) => void;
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
  const defaultTab = desktop ? "file" : "command";
  const [tab, setTab] = useState<SnippetTab>(defaultTab);
  const [error, setError] = useState<string | null>(null);
  const [profiles, setProfiles] = useState<GatewayProfile[] | null>(null);
  const [confirm, setConfirm] = useState<"revoke" | "replace" | null>(null);
  const [busy, setBusy] = useState(false);
  // Every box a person explicitly *un*checked, as `memory:read` /
  // `memory:write`. Absence means checked — so a memory this panel never
  // rendered a box for never ends up narrower by accident.
  const [unchecked, setUnchecked] = useState<Set<string>>(new Set());

  // Look for a live key for this app on mount, scoped to `client.name`, so a
  // panel opened again starts at "paste" instead of creating a second key.
  useEffect(() => {
    let cancelled = false;
    api
      .listTokens()
      .then((tokens) => {
        if (cancelled) return;
        const mine = tokens.find((key) => key.name === client.name && !key.revoked_at);
        if (mine) {
          setToken(mine);
          onTokenIssued?.(mine);
        }
      })
      .catch(() => {
        // No key store, or a passing failure: start at step 1.
      });
    return () => {
      cancelled = true;
    };
    // Intentionally scoped to `client.name`: re-run when the app changes, not
    // when the parent passes a new `onTokenIssued` closure.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client.name]);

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

  // A different tool set has different memories: what was unchecked for the
  // previous one must not narrow the next (reset during render, as React's
  // docs recommend for "reset state when a value changes").
  const [previousChoice, setPreviousChoice] = useState(profileChoice);
  if (profileChoice !== previousChoice) {
    setPreviousChoice(profileChoice);
    setUnchecked(new Set());
  }

  // Only a tool set that exists: when the suggested one is not among them,
  // the first one that is.
  const toolSet =
    profiles && profiles.length > 0 && !profiles.some((p) => p.path === profileChoice)
      ? profiles[0]!.path
      : profileChoice;
  const targetProfile = profiles?.find((candidate) => candidate.path === toolSet) ?? null;
  const memories = targetProfile?.vaults ?? [];
  const canPickToolSet = (profiles?.length ?? 0) > 1 && targetProfile !== null;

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

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const profile = token?.profile ?? toolSet;
  const connected = Boolean(token?.last_used_at);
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
    setIssuing(true);
    setError(null);
    try {
      // No `scopes` unless the picker was touched: the server's default
      // ("everything this tool set includes") decides the untouched case.
      const body =
        pickerTouched && explicitScopes.length > 0
          ? { name: client.name, profile: toolSet, scopes: explicitScopes }
          : { name: client.name, profile: toolSet };
      const result: CreatedToken = await api.createToken(body);
      setToken(result.info);
      setPlaintext(result.token);
      onTokenIssued?.(result.info);
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setIssuing(false);
    }
  }

  /** Every live key of this app except `keep`. */
  async function liveKeysOfThisApp(keep?: string): Promise<string[]> {
    const all = await api.listTokens();
    return all
      .filter((key) => key.name === client.name && !key.revoked_at && key.id !== keep)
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
    // plaintext exists: show it before anything else can fail.
    setToken(result.info);
    setPlaintext(result.token);
    setTab(defaultTab);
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

  // Watch for the first request once a key exists (no reload). Backs off
  // 3 s → … → 30 s (issue 384).
  const tokenId = token?.id ?? null;
  const tokenUsedAt = token?.last_used_at ?? null;
  useEffect(() => {
    if (!tokenId || tokenUsedAt) return;
    let cancelled = false;
    let delay = POLL_INITIAL_MS;
    let timer = 0;
    const tick = () => {
      api
        .listTokens()
        .then((tokens) => {
          const mine = tokens.find((key) => key.id === tokenId);
          if (!cancelled && mine?.last_used_at) setToken(mine);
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
  }, [tokenId, tokenUsedAt]);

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

  const status = connected
    ? { tone: "ok" as const, label: t.connected }
    : token
      ? { tone: "info" as const, label: t.waitingForFirstUse }
      : { tone: "neutral" as const, label: t.readyToConnect };
  const lastRequest =
    connected && token?.last_used_at
      ? t.connectedLastRequest(timeAgo(token.last_used_at, undefined, locale))
      : null;
  const description =
    lastRequest ??
    (token
      ? desktop
        ? t.keyCreatedDesktop
        : t.keyCreated
      : desktop
        ? t.introDesktop
        : t.intro(app));
  const tabs: { id: SnippetTab; label: string }[] = desktop
    ? [{ id: "file", label: t.desktopSettingsTab }, { id: "command", label: t.codexCliTab }]
    : [
        { id: "command", label: t.commandTab },
        { id: "prompt", label: t.promptTab },
        ...(configFile ? [{ id: "file" as const, label: t.configFileTab }] : []),
      ];
  const idPrefix = `connect-${client.id}`;

  return (
    <Card>
      <CardHeader
        title={t.title(desktop ? clientText(desktop.label, ct) : app)}
        description={description}
        actions={<StatusPill tone={status.tone}>{status.label}</StatusPill>}
      />

      {!token ? (
        <div className="connect-step">
          <StepNumber n={1} done={false} />
          <div className="connect-step__body">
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
                {wouldGrantNothing ? (
                  <p className="field__error" role="alert">
                    {t.selectOne}
                  </p>
                ) : null}
              </>
            ) : profiles !== null && targetProfile ? (
              <p className="t-sm t-muted">{t.noMemoryYet}</p>
            ) : (
              <p className="t-sm t-muted">{t.everyMemory}</p>
            )}
            {canPickToolSet && profiles ? (
              <Disclosure summary={t.advanced}>
                <ToolSetPicker
                  id={`${idPrefix}-toolset`}
                  profiles={profiles}
                  value={toolSet}
                  onChange={setProfileChoice}
                  appName={app}
                />
              </Disclosure>
            ) : null}
            <div className="row row--wrap">
              <Button
                variant="primary"
                onClick={createKey}
                loading={issuing}
                disabled={wouldGrantNothing}
              >
                {issuing ? t.creatingKey : t.createKey}
              </Button>
            </div>
            {error ? (
              <p className="field__error" role="alert">
                {error}
              </p>
            ) : null}
          </div>
        </div>
      ) : (
        <>
          <div className="connect-step">
            <StepNumber n={2} done={connected} />
            <div className="connect-step__body">
              <p className="connect-step__title">
                {desktop ? t.setUp : t.pasteInto(app)}
              </p>
              <Tabs
                label={t.howToConnect(app)}
                items={tabs}
                value={tab}
                onChange={setTab}
                idPrefix={idPrefix}
              />
              <div
                role="tabpanel"
                id={`${idPrefix}-${tab}-panel`}
                aria-labelledby={`${idPrefix}-${tab}`}
                className="stack stack--3"
              >
                {tab === "command" ? (
                  <div className="snippet snippet--wrap">
                    <code>{command}</code>
                    <Button size="sm" onClick={(e) => copy(command, t.command, e.currentTarget)}>
                      <CopyIcon className="icon--sm" />
                      {t.copy}
                    </Button>
                  </div>
                ) : tab === "file" && configFile ? (
                  <>
                    {desktop ? (
                      <ol className="numbered">
                        {clientText(desktop.steps, ct).map((step) => (
                          <li key={step}>{step}</li>
                        ))}
                      </ol>
                    ) : null}
                    <div className="snippet snippet--block">
                      <code>{configFile.content}</code>
                    </div>
                    {desktop ? (
                      <div>
                        <Button
                          size="sm"
                          onClick={(e) => copy(configFile.content, t.settings, e.currentTarget)}
                          disabled={!plaintext}
                        >
                          <CopyIcon className="icon--sm" />
                          {t.copySettings}
                        </Button>
                      </div>
                    ) : configFileHref ? (
                      <div className="row row--wrap">
                        <a className="btn btn--sm" href={configFileHref} download={configFile.filename}>
                          {t.download(configFile.filename)}
                        </a>
                        <span className="t-sm t-muted">{t.saveWhere(app)}</span>
                      </div>
                    ) : null}
                  </>
                ) : (
                  <>
                    <div className="snippet snippet--block">
                      <code>{prompt}</code>
                    </div>
                    <div className="row row--wrap">
                      <Button size="sm" onClick={(e) => copy(prompt, t.prompt, e.currentTarget)}>
                        <CopyIcon className="icon--sm" />
                        {t.copyPrompt}
                      </Button>
                      <span className="t-sm t-muted">{t.setsItselfUp}</span>
                    </div>
                  </>
                )}
              </div>
              {plaintext ? (
                <div className="stack stack--2">
                  <div className="keyline">
                    <span className="t-sm t-muted">{t.keyShownOnce}</span>
                    <code>{plaintext}</code>
                    <Button
                      size="sm"
                      variant="plain"
                      onClick={(e) => copy(plaintext, t.accessKey, e.currentTarget)}
                    >
                      <CopyIcon className="icon--sm" />
                      {t.copy}
                    </Button>
                  </div>
                  <p className="t-sm t-muted">{desktop ? t.keepKeyLocal : t.keyInCommand}</p>
                </div>
              ) : (
                <p className="t-sm t-muted">{t.keyLost}</p>
              )}
            </div>
          </div>
          <div className="connect-step">
            <StepNumber n={3} done={connected} />
            <div className="connect-step__body">
              <p className="connect-step__title">{t.test}</p>
              {desktop ? (
                <div className="snippet snippet--wrap">
                  <code>{prompt}</code>
                  <Button size="sm" onClick={(e) => copy(prompt, t.testPrompt, e.currentTarget)}>
                    <CopyIcon className="icon--sm" />
                    {t.copyTestPrompt}
                  </Button>
                </div>
              ) : null}
              {lastRequest && token?.last_used_at ? (
                <p className="t-sm" title={exactTime(token.last_used_at)}>
                  {lastRequest}
                </p>
              ) : (
                <>
                  {!desktop ? <p className="t-sm t-muted">{t.askApp(app)}</p> : null}
                  <Waiting>{t.waitingFirstRequest}</Waiting>
                </>
              )}
            </div>
          </div>
          {error ? (
            <p className="field__error card__note" role="alert">
              {error}
            </p>
          ) : null}
          <CardFoot>
            <Button size="sm" onClick={() => setConfirm("replace")} disabled={busy}>
              {t.replaceKey}
            </Button>
            <Button size="sm" variant="destructive" onClick={() => setConfirm("revoke")} disabled={busy}>
              {t.revokeAccess}
            </Button>
          </CardFoot>
        </>
      )}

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
        <p>{t.replaceBody(app)}</p>
      </ConfirmDialog>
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
