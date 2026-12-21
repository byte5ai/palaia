/**
 * The update flow that Settings › Updates and the dashboard's update banner
 * share (SPEC-501 amendment 2026-12-09, issue 822): what palaia offers, the
 * "Update now" request, following the update through the hub's restart to
 * its result. One copy of this logic, so the banner's "Update now" is
 * exactly the page's. Where this install has no update button, both show
 * `UpdateInstructions`.
 */
import { useCallback, useEffect, useState } from "react";

import type {
  UpdateChannel,
  UpdateCheckResponse,
  UpdateRefusal,
  UpdateRun,
  UpdateStatus,
} from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { POLL_INITIAL_MS } from "../../lib/polling";
import { updatesMessages } from "./Updates.messages";

export type UpdatesText = (typeof updatesMessages)["byLocale"]["en"];

/** An update the updater has not finished: requested, taken or running. */
export function isInProgress(status: UpdateStatus): boolean {
  return status.pending !== null || status.last_run?.state === "running";
}

function refusalCode(err: unknown): UpdateRefusal["code"] | undefined {
  if (!(err instanceof ApiError) || err.status !== 409) return undefined;
  return (err.body as { detail?: Partial<UpdateRefusal> } | null)?.detail?.code;
}

function refusalText(err: unknown, t: UpdatesText): string {
  const code = refusalCode(err);
  if (code === "no_updater") return t.refusedNoUpdater;
  if (code === "version_not_available") return t.refusedVersion;
  if (code === "already_running") return t.refusedRunning;
  return t.refusedOther;
}

export interface UpdateFlow {
  /** `undefined` while loading, `null` when the hub didn't answer. */
  status: UpdateStatus | null | undefined;
  /** `undefined` while loading, `null` when the hub didn't answer. */
  check: UpdateCheckResponse | null | undefined;
  checking: boolean;
  requesting: boolean;
  /** The hub stopped answering while an update runs: it is restarting. */
  unreachable: boolean;
  /** Following an update: requested, running, or the hub restarting. */
  polling: boolean;
  /** This view asked for the update, or found one under way: its result
   * is worth showing once it is in. */
  followed: boolean;
  /** The update button works on this install. */
  hasUpdater: boolean;
  error: string | null;
  runCheck: () => void;
  retry: () => void;
  changeChannel: (channel: UpdateChannel) => void;
  updateNow: (version: string) => void;
}

export function useUpdateFlow(): UpdateFlow {
  const t = useMessages(updatesMessages);
  const [status, setStatus] = useState<UpdateStatus | null | undefined>(undefined);
  const [check, setCheck] = useState<UpdateCheckResponse | null | undefined>(undefined);
  const [checking, setChecking] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [unreachable, setUnreachable] = useState(false);
  const [followed, setFollowed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [pollTick, setPollTick] = useState(0);

  /** Ask the registry again; "couldn't check" is a state, not an error. */
  const fetchCheck = useCallback(
    () =>
      api
        .updateCheck()
        .then(setCheck)
        .catch(() => setCheck(null)),
    [],
  );
  const runCheck = useCallback(() => {
    setChecking(true);
    void fetchCheck().finally(() => setChecking(false));
  }, [fetchCheck]);

  useEffect(() => {
    let cancelled = false;
    api
      .updateStatus()
      .then((value) => {
        if (cancelled) return;
        setStatus(value);
        if (isInProgress(value)) setFollowed(true);
      })
      .catch(() => {
        if (!cancelled) setStatus(null);
      });
    void fetchCheck();
    return () => {
      cancelled = true;
    };
  }, [attempt, fetchCheck]);

  const inProgress = status ? isInProgress(status) : false;
  const polling = inProgress || unreachable;

  // Follow an update while it runs — and through the restart in its middle.
  // Once it has finished, the offer has changed: check again.
  useEffect(() => {
    if (!polling) return;
    const timer = window.setTimeout(() => {
      api
        .updateStatus()
        .then((next) => {
          setUnreachable(false);
          setStatus(next);
          if (!isInProgress(next)) void fetchCheck();
        })
        .catch(() => setUnreachable(true))
        .finally(() => setPollTick((n) => n + 1));
    }, POLL_INITIAL_MS);
    return () => window.clearTimeout(timer);
  }, [polling, pollTick, fetchCheck]);

  const changeChannel = useCallback(
    (channel: UpdateChannel) => {
      setError(null);
      api
        .setUpdateChannel(channel)
        .then((next) => {
          setStatus(next);
          runCheck();
        })
        .catch(() => setError(t.channelSaveFailed));
    },
    [runCheck, t],
  );

  const updateNow = useCallback(
    (version: string) => {
      setError(null);
      setRequesting(true);
      api
        .requestUpdateInstall(version)
        .then(() => {
          setFollowed(true);
          // The request is in: the updater may restart the hub any moment
          // now, so no answer here means "restarting", and the view goes on
          // following the update instead of saying it didn't start.
          return api.updateStatus().then(setStatus, () => setUnreachable(true));
        })
        .catch((err: unknown) => {
          setError(refusalText(err, t));
          const code = refusalCode(err);
          // The button stopped working (or never did): load again, so the
          // command that does the update shows instead of the button.
          if (code === "no_updater") setAttempt((n) => n + 1);
          // Issue 882: a newer version replaced the offer — ask again, so
          // the button offers the version there is now.
          if (code === "version_not_available") runCheck();
          // Issue 882: an update started elsewhere (another tab, an agent)
          // — follow it here as if this view had asked for it.
          if (code === "already_running") {
            setFollowed(true);
            void api.updateStatus().then(setStatus, () => setUnreachable(true));
          }
        })
        .finally(() => setRequesting(false));
    },
    [runCheck, t],
  );

  return {
    status,
    check,
    checking,
    requesting,
    unreachable,
    polling,
    followed,
    hasUpdater: status ? status.updater !== null : Boolean(check?.updater_present),
    error,
    runCheck,
    retry: () => setAttempt((n) => n + 1),
    changeChannel,
    updateNow,
  };
}

/** After an update that didn't work: which version runs now, the one the
 * update started from (palaia went back to it, or never left it) or, when
 * going back did not work either, the one that answers instead. */
export function failedRunNote(
  run: UpdateRun,
  currentVersion: string,
  t: UpdatesText,
): string | null {
  if (run.state !== "failed" || !currentVersion) return null;
  return currentVersion === run.from_version
    ? t.stillRunning(currentVersion)
    : t.runningNow(currentVersion);
}

/** Where a running update is, as far as the dashboard can see it: 0 the
 * request waits for the host updater, 1 the updater fetches and installs the
 * new version, 2 the hub is down because palaia restarts with it. The
 * updater reports no finer progress, so the bar shows these real steps
 * rather than an invented percentage. */
export type ProgressPhase = 0 | 1 | 2;

export function progressPhase(status: UpdateStatus, unreachable: boolean): ProgressPhase {
  if (unreachable) return 2;
  if (status.pending && !status.pending.taken) return 0;
  return 1;
}

/** What an update under way is doing right now, in one sentence. */
export function progressText(status: UpdateStatus, unreachable: boolean, t: UpdatesText): string {
  const pending = status.pending;
  const version = pending?.version ?? status.last_run?.version ?? "";
  if (unreachable) return t.restarting;
  if (pending && !pending.taken) return t.waitingForUpdater(version);
  return t.updating(version);
}
