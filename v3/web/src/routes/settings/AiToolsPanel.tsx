/**
 * One row per AI tool on the palaia server (SPEC-701 "Install and sign in
 * from the dashboard"): its state, and the one action that moves it on —
 * Install, Sign in, Sign out. Used by Settings › AI tools and by the model
 * step of the first-run setup.
 */
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { Button, IconButton, LinkButton } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Card } from "../../components/Card";
import { ConfirmDialog } from "../../components/Dialog";
import { ListRow } from "../../components/ListRow";
import { StatusPill, type StatusTone } from "../../components/StatusPill";
import { useToast } from "../../components/Toast";
import type { AiToolRow, AiToolsView, AiToolState } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { useLocale, useMessages } from "../../lib/i18n";
import { screenText, stripAnsi } from "../../lib/terminalText";
import { CloseIcon } from "../../shell/icons";
import { aiToolsMessages } from "./AiTools.messages";
import { aiToolError, aiToolErrorText } from "./aiToolErrors";
import type { SignInEnd } from "./SignInTerminal";
import type { AiToolsState } from "./useAiTools";
import "./aiTools.css";

// The terminal library loads only when a sign-in opens.
const SignInTerminal = lazy(() =>
  import("./SignInTerminal").then((m) => ({ default: m.SignInTerminal })),
);

const TONE: Record<AiToolState, StatusTone> = {
  not_installed: "neutral",
  signed_out: "warn",
  sign_in_unknown: "warn",
  signed_in: "ok",
  checking: "info",
  check_incomplete: "warn",
  cannot_confine: "error",
};

interface InstallRun {
  kind: "install";
  tool: AiToolRow["tool"];
  /** What the installer printed so far, without colour codes. */
  text: string;
  exit: number | null;
  done: boolean;
  error: string | null;
}

type Active = InstallRun | { kind: "sign-in"; tool: AiToolRow["tool"] };

export function AiToolsPanel({
  tools,
  modelLink = true,
}: {
  tools: AiToolsState;
  /** Point to Settings › Model when this install has no helper (off in
   * setup, where the API key choice is on the same page). */
  modelLink?: boolean;
}) {
  const t = useMessages(aiToolsMessages);
  const locale = useLocale();
  const toast = useToast();
  const { view, error, reload } = tools;
  const [active, setActive] = useState<Active | null>(null);
  const [askSignOut, setAskSignOut] = useState<AiToolRow | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  if (view === undefined) {
    return (
      <div className="aitools-wait" role="status">
        <span className="radiocard__spinner" aria-hidden="true" />
        {t.loading}
      </div>
    );
  }
  if (view === null) {
    return (
      <Callout
        tone="error"
        title={t.loadFailed}
        actions={<Button onClick={() => void reload()}>{t.tryAgain}</Button>}
      >
        <p>{aiToolError(error, locale)}</p>
      </Callout>
    );
  }
  if (!view.available) {
    return (
      <Callout
        tone="info"
        title={t.unavailableTitle}
        actions={modelLink ? <LinkButton to="/settings/model">{t.toModel}</LinkButton> : undefined}
      >
        <p>{view.install === "pi" ? t.unavailableTextPi : t.unavailableText}</p>
      </Callout>
    );
  }

  const busy =
    active !== null && (active.kind === "sign-in" || (active.kind === "install" && !active.done));

  async function install(row: AiToolRow) {
    setActive({ kind: "install", tool: row.tool, text: "", exit: null, done: false, error: null });
    const update = (change: (run: InstallRun) => Partial<InstallRun>) =>
      setActive((current) =>
        current?.kind === "install" && current.tool === row.tool
          ? { ...current, ...change(current) }
          : current,
      );
    try {
      await api.installAiTool(row.tool, (line) => {
        if (line.type === "output") update((a) => ({ text: a.text + stripAnsi(line.text) }));
        else if (line.type === "exit") update(() => ({ exit: line.code }));
        else if (line.type === "error") update(() => ({ error: aiToolErrorText(line, locale) }));
      });
    } catch (err) {
      update(() => ({ error: aiToolError(err, locale) }));
    }
    update(() => ({ done: true }));
    await reload();
  }

  function signInEnded(row: AiToolRow, end: SignInEnd) {
    setActive(null);
    if (end.kind === "exit") {
      toast.show(
        end.timedOut
          ? t.signInTimedOut
          : end.code === 0
            ? t.signInDone(row.label)
            : t.signInEnded(row.label, end.code),
      );
    } else if (end.kind === "time-limit") {
      toast.show(t.signInTimedOut);
    }
    void reload();
  }

  async function signOut(row: AiToolRow) {
    setSigningOut(true);
    try {
      const result = await api.aiToolSignOut(row.tool);
      toast.show(result.ok ? t.signedOut(row.label) : t.signOutFailed(result.code));
    } catch (err) {
      toast.show(aiToolError(err, locale));
    } finally {
      setSigningOut(false);
      setAskSignOut(null);
    }
    await reload();
  }

  const moved = view.moved;
  const movedTools = moved
    ? new Intl.ListFormat(locale, { type: "conjunction" }).format(
        moved.tools.map((tool) => view.tools.find((row) => row.tool === tool)?.label ?? tool),
      )
    : "";

  return (
    <>
      {error ? (
        <Callout tone="error" title={t.loadFailed} role="alert">
          <p>{aiToolError(error, locale)}</p>
        </Callout>
      ) : null}
      {moved ? (
        <div data-testid="ai-tools-moved">
          <Callout tone="warn" title={t.movedTitle}>
            <p>{t.movedText(moved.from_user, view.helper?.user ?? "palaia-tools", movedTools)}</p>
          </Callout>
        </div>
      ) : null}
      <Card>
        {view.tools.map((row) => (
          <div
            key={row.tool}
            className={row.state === "cannot_confine" ? "aitools-row aitools-row--off" : "aitools-row"}
            data-testid={`ai-tool-${row.tool}`}
          >
            <ListRow
              title={row.label}
              description={rowText(row, view, t, locale)}
              trailing={
                <>
                  <StatusPill tone={TONE[row.state]} busy={row.state === "checking"}>
                    {stateLabel(row.state, t)}
                  </StatusPill>
                  <RowAction
                    row={row}
                    disabled={busy}
                    checking={tools.checking}
                    onInstall={() => void install(row)}
                    onSignIn={() => setActive({ kind: "sign-in", tool: row.tool })}
                    onSignOut={() => setAskSignOut(row)}
                    onCheckAgain={() => void tools.checkAgain()}
                  />
                </>
              }
            />
            {active?.tool === row.tool && active.kind === "install" ? (
              <InstallOutput row={row} active={active} onClose={() => setActive(null)} />
            ) : null}
            {active?.tool === row.tool && active.kind === "sign-in" ? (
              <div className="aitools-panel stack stack--3">
                <SignInHint row={row} />
                <Suspense fallback={<p className="t-muted">{t.loading}</p>}>
                  <SignInTerminal
                    tool={row.tool}
                    label={row.label}
                    onEnd={(end) => signInEnded(row, end)}
                  />
                </Suspense>
              </div>
            ) : null}
          </div>
        ))}
      </Card>
      <ConfirmDialog
        open={askSignOut !== null}
        onCancel={() => setAskSignOut(null)}
        onConfirm={() => askSignOut && void signOut(askSignOut)}
        title={askSignOut ? t.signOutTitle(askSignOut.label) : ""}
        confirmLabel={t.signOut}
        busy={signingOut}
      >
        <p>{t.signOutText}</p>
      </ConfirmDialog>
    </>
  );
}

type Texts = typeof aiToolsMessages.byLocale.en;

function stateLabel(state: AiToolState, t: Texts): string {
  switch (state) {
    case "not_installed":
      return t.stateNotInstalled;
    case "signed_out":
      return t.stateSignedOut;
    case "sign_in_unknown":
      return t.stateSignInUnknown;
    case "signed_in":
      return t.stateSignedIn;
    case "checking":
      return t.stateChecking;
    case "check_incomplete":
      return t.stateCheckIncomplete;
    case "cannot_confine":
      return t.stateCannotConfine;
  }
}

// The helper sends its hint in English; the dashboard shows its own,
// translated one for the tools it knows (issue #1238).
function signInHint(tool: string, t: Texts): string | null {
  switch (tool) {
    case "claude":
      return t.hintClaude;
    case "codex":
      return t.hintCodex;
    case "agy":
      return t.hintAgy;
    case "grok":
      return t.hintGrok;
    default:
      return null;
  }
}

/** What to do in the sign-in terminal, shown above it. */
function SignInHint({ row }: { row: AiToolRow }) {
  const t = useMessages(aiToolsMessages);
  const hint = signInHint(row.tool, t) ?? row.sign_in_hint;
  return hint ? <p className="t-sm">{hint}</p> : null;
}

// Why a restriction check ended without a verdict. The helper says it in
// English; its known reasons get the dashboard's words.
function checkIncompleteText(reason: string | null, t: Texts): string {
  if (reason && /timed out/i.test(reason)) return t.checkTimedOut;
  if (reason && /usage limit/i.test(reason)) return t.checkLimit;
  // The tool's own message, e.g. a provider refusing the server's region:
  // that is what the person can act on.
  const detail = reason ? /did not finish \((.+)\)/.exec(reason)?.[1] : undefined;
  if (detail && !/^exit code \d+$/.test(detail)) return t.checkFailedWith(detail.slice(0, 300));
  return t.checkFailed;
}

/**
 * The row's text under the name: facts only (version, plan) and what needs
 * saying beyond the state pill (issue #1240). `undefined` when there is
 * nothing to add.
 */
function rowText(row: AiToolRow, view: AiToolsView, t: Texts, locale: string): ReactNode {
  const facts: string[] = [];
  if (row.version && row.state !== "not_installed") facts.push(t.version(row.version));
  if (row.state === "signed_in" && row.plan) facts.push(t.plan(row.plan));
  let note: string | null = null;
  if (row.state === "checking") note = t.checkingTakes;
  else if (row.state === "check_incomplete") note = checkIncompleteText(row.confinement_reason, t);
  else if (row.state === "cannot_confine") {
    note = row.confinement_reason ? t.cannotConfine(row.confinement_reason) : t.cannotConfineNoReason;
  }
  let ram: string | null = null;
  if (row.ram_warning) {
    const mb = view.helper?.mem_mb;
    ram = mb
      ? t.ramWarning(
          row.label,
          new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(mb / 1024),
        )
      : t.ramWarningUnknown(row.label);
  }
  const route = routeText(row, t);
  if (facts.length === 0 && note === null && ram === null && route === null) return undefined;
  return (
    <>
      {facts.length > 0 ? <span className="aitools-note">{facts.join(" · ")}</span> : null}
      {note ? <span className="aitools-note">{note}</span> : null}
      {ram ? <span className="aitools-warn">{ram}</span> : null}
      {route ? (
        <span className={route.warn ? "aitools-warn" : "aitools-note"}>
          {route.text} <Link to="/settings/network">{t.routeSettings}</Link>
        </span>
      ) : null}
    </>
  );
}

/**
 * The tool's network route (SPEC-709), when it is not direct: why it
 * can't be used now, or whether palaia keeps the tool on it. `null` for a
 * tool on the direct route.
 */
function routeText(row: AiToolRow, t: Texts): { text: string; warn: boolean } | null {
  if (row.route_error) return { text: t.routeUnavailable(row.route_error), warn: true };
  if (!row.found || row.route_enforced === null) return null;
  if (row.route_enforced) return { text: t.routeEnforced, warn: false };
  return {
    text: row.route_enforcement_reason
      ? t.routeNotEnforced(row.route_enforcement_reason)
      : t.routeNotEnforcedNoReason,
    warn: true,
  };
}

function RowAction({
  row,
  disabled,
  checking,
  onInstall,
  onSignIn,
  onSignOut,
  onCheckAgain,
}: {
  row: AiToolRow;
  disabled: boolean;
  checking: boolean;
  onInstall: () => void;
  onSignIn: () => void;
  onSignOut: () => void;
  onCheckAgain: () => void;
}) {
  const t = useMessages(aiToolsMessages);
  switch (row.state) {
    case "not_installed":
      return (
        <Button size="sm" onClick={onInstall} disabled={disabled}>
          {t.install}
        </Button>
      );
    case "signed_out":
      return (
        <Button size="sm" variant="primary" onClick={onSignIn} disabled={disabled}>
          {t.signIn}
        </Button>
      );
    case "check_incomplete":
      return (
        <Button size="sm" onClick={onCheckAgain} loading={checking} disabled={disabled}>
          {t.checkAgain}
        </Button>
      );
    case "signed_in":
    case "sign_in_unknown":
    case "checking":
    case "cannot_confine":
      return row.can_sign_out && row.signed_in ? (
        <Button size="sm" onClick={onSignOut} disabled={disabled}>
          {t.signOut}
        </Button>
      ) : null;
  }
}

function InstallOutput({
  row,
  active,
  onClose,
}: {
  row: AiToolRow;
  active: InstallRun;
  onClose: () => void;
}) {
  const t = useMessages(aiToolsMessages);
  const log = useRef<HTMLPreElement>(null);
  // Follow the output as it arrives.
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [active.text]);
  const status = !active.done
    ? t.installing(row.label)
    : active.error
      ? active.error
      : active.exit === null
        ? t.installNoResult
        : active.exit === 0
          ? t.installDone(row.label)
          : t.installFailed(active.exit);
  return (
    <div className="aitools-panel stack stack--3">
      <div className="row row--between">
        <p className={active.done && active.exit !== 0 ? "field__error" : "t-strong"} role="status">
          {status}
        </p>
        {active.done ? (
          <IconButton title={t.close} onClick={onClose}>
            <CloseIcon className="icon" />
          </IconButton>
        ) : null}
      </div>
      <pre className="aitools-log" ref={log} role="log" aria-label={t.installOutput(row.label)}>
        {screenText(active.text)}
      </pre>
    </div>
  );
}
