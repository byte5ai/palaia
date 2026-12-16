/**
 * Settings › Devices (SPEC-705): the computers signed in to use the owner's
 * saved credentials through palaia, "Add a device" with exactly one line per
 * system, sign-ins waiting for the owner, and signing a device out.
 *
 * `DeviceConfirm` is the page a device's sign-in link opens
 * (`/devices/confirm?code=ABCD-EFGH`): who asks (name, system,
 * time, code) and Approve / Deny. Both need the owner's dashboard session,
 * in every mode (SPEC-705 "Safety"): on a hub whose dashboard asks nobody
 * to sign in the hub answers 403, and both screens say why and offer to
 * turn sign-in on instead. The hub never sends a device key or a device
 * code to the dashboard; nothing here could show one.
 *
 * Not an MCP App (MASTERPLAN §4 rule 8): approving a device and signing one
 * out are security-sensitive owner actions, like entering a credential.
 */
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmDialog,
  ErrorState,
  InlineEmpty,
  LabeledInput,
  LinkButton,
  ListRow,
  LoadingState,
  PageHeader,
  SignInRequired,
  Table,
  useToast,
} from "../../components";
import {
  api,
  ApiError,
  type DeviceRow,
  type DeviceSignIn,
  type DevicesView,
} from "../../lib/api/client";
import { exactTime, shortDateTime, timeAgo } from "../../lib/format";
import { browserLocale, useLocale, useMessages } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { useCopy } from "../../lib/useCopy";
import { CopyIcon } from "../../shell/icons";
import { devicesMessages } from "./Devices.messages";

/** How often the screen looks for a newly pasted line's sign-in. */
export const DEVICES_REFRESH_MS = 3000;

type Text = (typeof devicesMessages)["byLocale"]["en"];

function systemName(platform: string, t: Text): string {
  const [os, arch] = platform.split("-", 2);
  return arch ? `${t.os(os)} · ${t.arch(arch)}` : t.os(platform);
}

export function Devices() {
  const locale = browserLocale();
  return (
    <LocaleProvider locale={locale}>
      <DevicesScreen />
    </LocaleProvider>
  );
}

export function DeviceConfirm() {
  const locale = browserLocale();
  return (
    <LocaleProvider locale={locale}>
      <ConfirmScreen />
    </LocaleProvider>
  );
}

function CopyLine({ label, line }: { label: string; line: string }) {
  const t = useMessages(devicesMessages);
  const copy = useCopy();
  const code = useRef<HTMLElement>(null);
  return (
    <div className="stack stack--1">
      <p className="t-strong">{label}</p>
      <div className="snippet snippet--wrap">
        <code ref={code}>{line}</code>
        <Button
          size="sm"
          title={t.copyTitle}
          aria-label={`${t.copyTitle}: ${label}`}
          onClick={() => {
            void copy(line, {
              copied: t.copied,
              failed: t.copyFailed,
              select: code.current,
            });
          }}
        >
          <CopyIcon className="icon--sm" />
          {t.copy}
        </Button>
      </div>
    </div>
  );
}

function DevicesScreen() {
  const t = useMessages(devicesMessages);
  const locale = useLocale();
  const toast = useToast();
  const [view, setView] = useState<DevicesView | null | undefined>(undefined);
  const [blocked, setBlocked] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [toSignOut, setToSignOut] = useState<DeviceRow | null>(null);

  const [refresh, setRefresh] = useState(0);
  // The moment the list was read, for "2 min ago" (render stays pure).
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    let cancelled = false;
    const read = () => {
      api
        .devices()
        .then((value) => {
          if (cancelled) return;
          setView(value);
          setBlocked(false);
          setNow(Date.now());
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          // 403: nobody is signed in to this dashboard — a state with a fix.
          if (err instanceof ApiError && err.status === 403) setBlocked(true);
          else setView((previous) => previous ?? null);
        });
    };
    read();
    const timer = window.setInterval(read, DEVICES_REFRESH_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [attempt, refresh]);

  const header = (
    <PageHeader
      title={t.title}
      description={t.description}
      back={{ to: "/settings", label: t.back }}
    />
  );

  if (blocked) {
    return (
      <div className="stack narrow">
        {header}
        <SignInRequired
          testId="devices-need-sign-in"
          title={t.needsSignInTitle}
          reason={t.needsSignInText}
        />
      </div>
    );
  }
  if (view === undefined) {
    return (
      <div className="stack narrow">
        {header}
        <LoadingState label={t.loading} />
      </div>
    );
  }
  if (view === null) {
    return (
      <div className="stack narrow">
        {header}
        <ErrorState
          title={t.loadErrorTitle}
          onRetry={() => setAttempt((n) => n + 1)}
        >
          {t.loadErrorText}
        </ErrorState>
      </div>
    );
  }

  const decide = async (signIn: DeviceSignIn, approve: boolean) => {
    setBusy(signIn.user_code);
    try {
      if (approve) await api.approveDeviceSignIn(signIn.user_code);
      else await api.denyDeviceSignIn(signIn.user_code);
      toast.show(approve ? t.approved(signIn.name) : t.denied(signIn.name));
    } catch {
      toast.show(t.decideFailed);
    } finally {
      setBusy(null);
      setRefresh((n) => n + 1);
    }
  };

  const signOut = async (device: DeviceRow) => {
    setBusy(device.id);
    try {
      await api.revokeDevice(device.id);
      toast.show(t.signedOut(device.name));
      setToSignOut(null);
    } catch {
      toast.show(t.signOutFailed);
    } finally {
      setBusy(null);
      setRefresh((n) => n + 1);
    }
  };

  return (
    <div className="stack narrow">
      {header}

      <Card>
        <CardHeader title={t.addTitle} description={t.addDescription} />
        <div className="card__body stack stack--3">
          <CopyLine label={t.unixLabel} line={view.add.unix} />
          <CopyLine label={t.windowsLabel} line={view.add.windows} />
        </div>
      </Card>

      {view.pending.length > 0 ? (
        <Card>
          <CardHeader
            title={t.waitingTitle}
            description={t.waitingDescription}
          />
          {view.pending.map((signIn) => (
            <ListRow
              key={signIn.user_code}
              title={signIn.name}
              description={`${systemName(signIn.platform, t)} · ${t.code(signIn.user_code)}`}
              meta={t.requested(
                timeAgo(signIn.requested_at * 1000, now, locale),
              )}
              trailing={
                <div className="row row--tight">
                  <Button
                    size="sm"
                    onClick={() => void decide(signIn, false)}
                    disabled={busy === signIn.user_code}
                  >
                    {t.deny}
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => void decide(signIn, true)}
                    loading={busy === signIn.user_code}
                  >
                    {t.approve}
                  </Button>
                </div>
              }
            />
          ))}
        </Card>
      ) : null}

      <Card>
        <CardHeader title={t.listTitle} />
        {view.devices.length === 0 ? (
          <div className="card__body">
            <InlineEmpty>{t.empty}</InlineEmpty>
          </div>
        ) : (
          <Table<DeviceRow>
            caption={t.listTitle}
            rows={view.devices}
            columns={[
              { key: "name", header: t.colName, render: (d) => d.name },
              {
                key: "system",
                header: t.colSystem,
                render: (d) => systemName(d.platform, t),
              },
              {
                key: "signed_in",
                header: t.colSignedIn,
                render: (d) => (
                  <span title={exactTime(d.signed_in_at * 1000, locale)}>
                    {shortDateTime(d.signed_in_at * 1000, undefined, locale)}
                  </span>
                ),
              },
              {
                key: "last_use",
                header: t.colLastUse,
                render: (d) =>
                  d.last_used_at === null ? (
                    <span className="t-muted">{t.never}</span>
                  ) : (
                    <span title={exactTime(d.last_used_at * 1000, locale)}>
                      {timeAgo(d.last_used_at * 1000, now, locale)}
                    </span>
                  ),
              },
              {
                key: "actions",
                header: <span className="sr-only">{t.signOut}</span>,
                render: (d) => (
                  <Button
                    size="sm"
                    onClick={() => setToSignOut(d)}
                    aria-label={`${t.signOut}: ${d.name}`}
                  >
                    {t.signOut}
                  </Button>
                ),
              },
            ]}
          />
        )}
      </Card>

      <ConfirmDialog
        open={toSignOut !== null}
        onCancel={() => setToSignOut(null)}
        onConfirm={() => {
          if (toSignOut) void signOut(toSignOut);
        }}
        title={toSignOut ? t.signOutTitle(toSignOut.name) : ""}
        confirmLabel={t.signOutConfirm}
        destructive
        busy={toSignOut !== null && busy === toSignOut.id}
      >
        <p>{t.signOutText}</p>
      </ConfirmDialog>
    </div>
  );
}

type ConfirmOutcome =
  | { kind: "missing" }
  | { kind: "failed" }
  | { kind: "shown"; signIn: DeviceSignIn }
  | { kind: "done"; approved: boolean }
  | { kind: "blocked" };

type ConfirmState =
  | { kind: "enter" }
  | { kind: "loading" }
  | { kind: "blocked" }
  | ConfirmOutcome;

function ConfirmScreen() {
  const t = useMessages(devicesMessages);
  const locale = useLocale();
  const [params, setParams] = useSearchParams();
  const code = (params.get("code") ?? "").trim();
  const [typed, setTyped] = useState("");
  // What the hub said about which code; a code without an answer yet is
  // still loading.
  const [result, setResult] = useState<{
    code: string;
    outcome: ConfirmOutcome;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    api
      .deviceSignIn(code)
      .then((signIn) => {
        if (!cancelled) setResult({ code, outcome: { kind: "shown", signIn } });
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const kind =
          err instanceof ApiError && err.status === 404
            ? "missing"
            : err instanceof ApiError && err.status === 403
              ? "blocked"
              : "failed";
        setResult({ code, outcome: { kind } });
      });
    return () => {
      cancelled = true;
    };
  }, [code, attempt]);

  const state: ConfirmState = !code
    ? { kind: "enter" }
    : result && result.code === code
      ? result.outcome
      : { kind: "loading" };

  const reload = () => {
    setResult(null);
    setAttempt((n) => n + 1);
  };

  const header = (
    <PageHeader
      title={t.confirmTitle}
      description={t.confirmDescription}
      back={{ to: "/settings/devices", label: t.title }}
    />
  );

  const submitCode = (event: FormEvent) => {
    event.preventDefault();
    if (typed.trim()) setParams({ code: typed.trim() });
  };

  const decide = async (signIn: DeviceSignIn, approve: boolean) => {
    setBusy(true);
    try {
      if (approve) await api.approveDeviceSignIn(signIn.user_code);
      else await api.denyDeviceSignIn(signIn.user_code);
      setResult({ code, outcome: { kind: "done", approved: approve } });
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setResult({ code, outcome: { kind: "missing" } });
      } else if (err instanceof ApiError && err.status === 403) {
        setResult({ code, outcome: { kind: "blocked" } });
      } else if (err instanceof ApiError && err.status === 409) reload();
      else setResult({ code, outcome: { kind: "failed" } });
    } finally {
      setBusy(false);
    }
  };

  let body;
  if (state.kind === "enter" || state.kind === "missing") {
    body = (
      <>
        {state.kind === "missing" ? (
          <Callout tone="warn" title={t.notFoundTitle} role="alert">
            {t.notFoundText}
          </Callout>
        ) : null}
        <Card>
          <form className="card__body stack stack--2" onSubmit={submitCode}>
            <LabeledInput
              label={t.enterCode}
              hint={t.enterCodeHint}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              autoComplete="off"
              spellCheck={false}
            />
            <div>
              <Button type="submit" variant="primary">
                {t.continue}
              </Button>
            </div>
          </form>
        </Card>
      </>
    );
  } else if (state.kind === "loading") {
    body = <LoadingState label={t.loading} />;
  } else if (state.kind === "blocked") {
    body = (
      <SignInRequired
        testId="devices-need-sign-in"
        title={t.needsSignInTitle}
        reason={t.needsSignInText}
      />
    );
  } else if (state.kind === "failed") {
    body = (
      <ErrorState title={t.loadErrorTitle} onRetry={reload}>
        {t.loadErrorText}
      </ErrorState>
    );
  } else if (state.kind === "done") {
    body = (
      <Callout
        tone={state.approved ? "ok" : "info"}
        title={state.approved ? t.doneApproved : t.doneDenied}
        role="status"
        actions={<LinkButton to="/settings/devices">{t.toDevices}</LinkButton>}
      />
    );
  } else {
    const { signIn } = state;
    const pending = signIn.state === "pending";
    body = (
      <Card>
        <CardHeader title={t.wantsTitle(signIn.name)} />
        <ListRow title={t.fieldName} trailing={signIn.name} />
        <ListRow
          title={t.fieldSystem}
          trailing={systemName(signIn.platform, t)}
        />
        <ListRow
          title={t.fieldTime}
          trailing={
            <span title={exactTime(signIn.requested_at * 1000, locale)}>
              {shortDateTime(signIn.requested_at * 1000, undefined, locale)}
            </span>
          }
        />
        <ListRow
          title={t.fieldCode}
          trailing={<code>{signIn.user_code}</code>}
        />
        <div className="card__body stack stack--2">
          {pending ? (
            <>
              <p className="t-muted">{t.matchHint}</p>
              <div className="row row--tight">
                <Button
                  onClick={() => void decide(signIn, false)}
                  disabled={busy}
                >
                  {t.deny}
                </Button>
                <Button
                  variant="primary"
                  onClick={() => void decide(signIn, true)}
                  loading={busy}
                >
                  {t.approve}
                </Button>
              </div>
            </>
          ) : (
            <Callout tone="info" title={t.alreadyDecided} />
          )}
        </div>
      </Card>
    );
  }

  return (
    <div className="stack narrow">
      {header}
      {body}
    </div>
  );
}
