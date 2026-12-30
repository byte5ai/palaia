/**
 * Overview: is palaia running, and what needs me?
 *
 * The verdict first ("palaia is running", "Finish setting up palaia",
 * "Can't reach palaia"), a few pills that summarise the state, the one next
 * action when there is one, then a card per area — each linking to its
 * detail — and the live activity feed. The health words are the sidebar's
 * (`lib/health.ts`), so the two never disagree.
 */
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardHeader,
  Disclosure,
  ErrorState,
  InlineEmpty,
  LinkButton,
  ListRow,
  LoadingState,
  PageHeader,
  RestartCallout,
  StatusPill,
} from "../components";
import { useToast } from "../components/Toast";
import type {
  AiToolsMoved,
  AiToolsView,
  BackupTargetsResponse,
  FunnelStatus,
  InstalledAddon,
  MemoryUse,
  ModelView,
  NoticeKey,
  Notices,
  RecentChange,
  SetupStatus,
  TokenInfo,
  VaultSummary,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { buildFeed } from "../lib/activityFeed";
import { updatesSignature } from "../lib/addonUpdates";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { exactTime, memorySize, spokenDuration, timeAgo } from "../lib/format";
import { hubHealth } from "../lib/health";
import { type Locale, messagesFor, useLocale, useMessages } from "../lib/i18n";
import { nextPollDelay, POLL_INITIAL_MS } from "../lib/polling";
import { TOOL_LABELS, tidyUpNeed } from "../lib/tidyUp";
import {
  ClientsIcon,
  ErrorIcon,
  ExplorerIcon,
  InfoIcon,
  ReviewIcon,
  VaultsIcon,
  WarningIcon,
} from "../shell/icons";
import { homeMessages } from "./Home.messages";
import { CHECKING_POLL_MS } from "./settings/useAiTools";

/** Issue 1058: the start-up problems used to show only on the setup page,
 * which nothing links to once setup is done. Each one names the page that
 * fixes it, when there is one; this is the button to it. */
type HomeText = (typeof homeMessages.byLocale)["en"];

function problemPageLabel(page: string, t: HomeText): string {
  if (page === "/settings/credentials") return t.openCredentials;
  if (page === "/settings/backups") return t.openBackups;
  return t.open;
}

/** Issue 612: two different things. `notes` are in the full-text index and
 * can be found by their words right away; `ready`/`pending`/`failed` count
 * the search index's parts (embedding chunks — a note has one or more), which
 * add finding notes by meaning and are built in the background. */
interface IndexProgress {
  notes: number;
  ready: number;
  pending: number;
  failed: number;
}

async function loadIndex(vaultKeys: string[]): Promise<IndexProgress> {
  const statuses = await Promise.all(vaultKeys.map((key) => api.indexStatus(key).catch(() => null)));
  const progress: IndexProgress = { notes: 0, ready: 0, pending: 0, failed: 0 };
  for (const status of statuses) {
    if (!status) continue;
    progress.notes += status.notes;
    // Not being built: switched off, or it can't run here — never "in progress".
    if (!status.embeds.enabled || !status.embeds.available) continue;
    progress.ready += status.embeds.ready;
    progress.pending += status.embeds.pending;
    progress.failed += status.embeds.failed;
  }
  return progress;
}

/** Same arithmetic as the hub's `embed_progress` (SPEC-210). */
function indexPercent(progress: IndexProgress): number {
  const total = progress.ready + progress.pending + progress.failed;
  return total === 0 ? 100 : Math.round((100 * progress.ready) / total);
}

/** How often the server's memory and disk space are read while the page is open. */
const MEMORY_POLL_MS = 30_000;

type BackupState = BackupTargetsResponse | "needs-sign-in" | null | undefined;

/** Where a browser kept its own dismissals before issue #1201 moved them to
 * the hub; read once to carry them over, then removed. */
const LEGACY_CELEBRATION_KEY = "palaia.overview.first-note-seen";
const LEGACY_TOOLS_MOVED_KEY = "palaia.overview.ai-tools-moved-seen";

type Dismissed = Notices["dismissed"];

function movedSignature(moved: AiToolsMoved): string {
  return `${moved.from_user}:${moved.tools.join(",")}`;
}

function readValue(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function removeValue(key: string): void {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // nothing to carry over then
  }
}

/** Issue #1201: a dismissal this browser stored itself before the hub kept
 * them goes to the hub once, unless the hub already has one for that notice.
 * Issue #1210: a browser's dismissal of the AI tools move shown right now
 * (`moved`) also replaces an older one the hub holds, which would otherwise
 * bring the notice back. */
async function carryOverLegacy(dismissed: Dismissed, moved: AiToolsMoved | null): Promise<Dismissed> {
  let current = dismissed;
  const celebration = readValue(LEGACY_CELEBRATION_KEY) === "1" ? "1" : null;
  const shownMove = moved === null ? null : movedSignature(moved);
  const legacy: [NoticeKey, string, string | null, string | null][] = [
    ["first-memory", LEGACY_CELEBRATION_KEY, celebration, "1"],
    ["ai-tools-moved", LEGACY_TOOLS_MOVED_KEY, readValue(LEGACY_TOOLS_MOVED_KEY), shownMove],
  ];
  for (const [notice, storageKey, value, shown] of legacy) {
    if (value === null) continue;
    const held = current[notice];
    if (held === undefined || (held !== value && value === shown)) {
      try {
        current = (await api.dismissNotice(notice, value)).dismissed;
      } catch {
        continue; // kept for the next visit
      }
    }
    removeValue(storageKey);
  }
  return current;
}

function lastBackup(
  state: BackupState,
  locale: Locale,
): { tone: "ok" | "warn" | "neutral" | "error"; line: string } {
  const t = messagesFor(homeMessages, locale);
  if (state === undefined) return { tone: "neutral", line: t.loading };
  if (state === "needs-sign-in") {
    return { tone: "warn", line: t.backupSignIn };
  }
  if (state === null) return { tone: "neutral", line: t.backupDownload };
  const runs = state.targets
    .map((target) => target.last_run)
    .filter((run): run is NonNullable<typeof run> => Boolean(run));
  if (runs.length === 0) {
    return state.targets.length > 0
      ? { tone: "neutral", line: t.backupNone }
      : { tone: "neutral", line: t.backupNoAuto };
  }
  const newest = runs.reduce((a, b) => (a.finished_at > b.finished_at ? a : b));
  const ago = timeAgo(newest.finished_at * 1000, undefined, locale);
  if (!newest.ok) return { tone: "error", line: t.backupFailed(ago) };
  return { tone: "ok", line: t.backupLast(ago) };
}

function VerdictIcon({ tone }: { tone: "ok" | "warn" | "error" | "info" | "neutral" }) {
  const Icon = tone === "ok" ? ReviewIcon : tone === "error" ? ErrorIcon : tone === "warn" ? WarningIcon : InfoIcon;
  return (
    <span className={`verdict__icon verdict__icon--${tone}`} aria-hidden="true">
      <Icon className="icon" />
    </span>
  );
}


export function Home() {
  const t = useMessages(homeMessages);
  const locale = useLocale();
  const stream = useOutletContext<EventStreamState>();
  const [attempt, setAttempt] = useState(0);
  const [vaults, setVaults] = useState<VaultSummary[] | null>(null);
  // Issue 378: a failed listing must never read as "nothing here yet".
  const [vaultsError, setVaultsError] = useState<string | null>(null);
  // No answer at all (not an error answer): palaia itself is unreachable.
  const [vaultsUnreachable, setVaultsUnreachable] = useState(false);
  const [toFile, setToFile] = useState<number | null>(null);
  const [index, setIndex] = useState<IndexProgress | null>(null);
  const [tokens, setTokens] = useState<TokenInfo[] | null>(null);
  const [tokensError, setTokensError] = useState<string | null>(null);
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  // Issue 1221: whether a model files and tidies up; null until it answered.
  const [model, setModel] = useState<ModelView | null>(null);
  const [declining, setDeclining] = useState(false);
  // Only read while an AI tool is the chosen model: whether it still works.
  // `undefined` until the list answered, `null` when it could not be read.
  const [tools, setTools] = useState<AiToolsView | null | undefined>(undefined);
  const [backups, setBackups] = useState<BackupState>(undefined);
  const [funnel, setFunnel] = useState<FunnelStatus | null>(null);
  const [loadedChanges, setLoadedChanges] = useState<RecentChange[]>([]);
  const [toolsMoved, setToolsMoved] = useState<AiToolsMoved | null>(null);
  // Issue #1215: installed add-ons with an update waiting.
  const [addonUpdates, setAddonUpdates] = useState<InstalledAddon[]>([]);
  const [memory, setMemory] = useState<MemoryUse["server"]>(null);
  const [disk, setDisk] = useState<MemoryUse["disk"]>(null);
  // Issue 1288: the palaia agents whose last runs all failed, by name.
  const [failingAgents, setFailingAgents] = useState<string[]>([]);
  // Issue #1201: kept on the hub; null until it answered, and the one-time
  // notices wait for it rather than flash up and vanish.
  const [dismissed, setDismissed] = useState<Dismissed | null>(null);
  // Dismissals sent to the hub that have not answered yet (issue #1210).
  const pendingDismissals = useRef<Dismissed>({});
  const toast = useToast();
  const feed = buildFeed(stream.recentChanges, loadedChanges, undefined, locale);
  const health = hubHealth(stream, locale);

  useEffect(() => {
    let cancelled = false;
    api
      .listVaults()
      .then(async (list) => {
        if (cancelled) return;
        setVaultsError(null);
        setVaultsUnreachable(false);
        setVaults(list);
        const inbox = await Promise.all(list.map((v) => api.inboxStatus(v.key).catch(() => null)));
        if (cancelled) return;
        setToFile(inbox.reduce((sum, status) => sum + (status?.count ?? 0), 0));
        const progress = await loadIndex(list.map((v) => v.key));
        if (!cancelled) setIndex(progress);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setVaultsUnreachable(!(err instanceof ApiError));
        setVaultsError(describeApiError(err));
      });
    api
      .listTokens()
      .then((list) => {
        if (cancelled) return;
        setTokens(list);
        setTokensError(null);
      })
      .catch((err: unknown) => {
        // Not "no app connected": nobody knows (issue 1376).
        if (!cancelled) setTokensError(describeApiError(err));
      });
    const moved = api.aiToolsMoved().catch(() => null); // older hubs: nothing moved
    moved.then((value) => {
      if (!cancelled) setToolsMoved(value);
    });
    api
      .model()
      .then(async (value) => {
        if (cancelled) return;
        setModel(value);
        if (value.choice !== "tool") return;
        const state = await api.aiTools().catch(() => null);
        if (!cancelled) setTools(state);
      })
      .catch(() => {
        // older hubs, or not allowed: nothing to say about tidying up
      });
    api
      .listInstalledAddons()
      .then((list) => {
        if (!cancelled) setAddonUpdates(list.filter((addon) => addon.update_available));
      })
      .catch(() => {
        // no add-on list: nothing to say about their updates this time
      });
    Promise.all([api.notices(), moved])
      .then(([value, movedNow]) => carryOverLegacy(value.dismissed, movedNow))
      .then((value) => {
        if (!cancelled) setDismissed(value);
      })
      .catch(() => {
        // no answer: the one-time notices stay hidden this time
      });
    api
      .setupStatus()
      .then((value) => {
        if (!cancelled) setSetup(value);
      })
      .catch(() => {
        // older hubs, or a hub mid-restart: the page works without it
      });
    api
      .listBackupTargets()
      .then((value) => {
        if (!cancelled) setBackups(value);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const gated = err instanceof ApiError && (err.status === 401 || err.status === 403);
        setBackups(gated ? "needs-sign-in" : null);
      });
    api
      .recentActivity()
      .then((changes) => {
        if (!cancelled) setLoadedChanges(changes);
      })
      .catch(() => {
        // the live feed still works; the list just starts empty
      });
    api
      .funnelStatus()
      .then((status) => {
        if (!cancelled) setFunnel(status);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  // Issues 1350 and 1397: the server's memory and disk space, read again while the page is open.
  useEffect(() => {
    let cancelled = false;
    const read = () => {
      api
        .memoryUse()
        .then((use) => {
          if (cancelled) return;
          setMemory(use.server);
          setDisk(use.disk);
        })
        .catch(() => {
          // older hubs, or no answer: nothing to say about either
        });
    };
    read();
    const id = window.setInterval(read, MEMORY_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [attempt]);

  // Issue 1288: from the agents' own state, so the warning is there after a
  // restart too; read again whenever a run ended, so it goes with the first
  // run that succeeds.
  const agentRuns = stream.agentRunCount ?? 0;
  useEffect(() => {
    let cancelled = false;
    api
      .listAgents()
      .then((list) => {
        if (cancelled) return;
        setFailingAgents(list.filter((view) => view.failing).map((view) => view.agent.name));
      })
      .catch(() => {
        // no agents on this server, or no answer: nothing to say this time
      });
    return () => {
      cancelled = true;
    };
  }, [attempt, agentRuns]);

  // SPEC-504: wait for the first saved note without a refresh button,
  // backing off (issue 384) and stopping once it arrived.
  const firstMemoryAt = funnel?.first_memory_at ?? null;
  useEffect(() => {
    if (firstMemoryAt) return;
    let cancelled = false;
    let delay = POLL_INITIAL_MS;
    let timer = 0;
    const tick = () => {
      api
        .funnelStatus()
        .then((status) => {
          if (!cancelled) setFunnel(status);
        })
        .catch(() => {})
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
  }, [firstMemoryAt]);

  // Issue 612: while the search index is being built, follow it — backing
  // off like the poll above — and stop once nothing is pending.
  const indexBuilding = (index?.pending ?? 0) > 0;
  const vaultKeys = (vaults ?? []).map((vault) => vault.key).join("\n");
  useEffect(() => {
    if (!indexBuilding || !vaultKeys) return;
    let cancelled = false;
    let delay = POLL_INITIAL_MS;
    let timer = 0;
    const keys = vaultKeys.split("\n");
    const tick = () => {
      loadIndex(keys)
        .then((progress) => {
          if (!cancelled) setIndex(progress);
        })
        .catch(() => {})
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
  }, [indexBuilding, vaultKeys]);

  const activeTokens = (tokens ?? []).filter((token) => !token.revoked_at);
  const connected = activeTokens
    .filter((token) => token.last_used_at)
    .sort((a, b) => (b.last_used_at ?? "").localeCompare(a.last_used_at ?? ""));
  // An AI app that signs in with the owner account (ChatGPT, Claude, the
  // extension on a hub with sign-in) uses no access key, so the keys can't
  // show it; the hub records the first request of any app
  // (`client_connected`). Counted only while sign-in runs and no key shows
  // a connection: that record is kept once ever, so it can't tell how many
  // apps, and a key's own use already counts.
  const signedInApp =
    connected.length === 0 && Boolean(setup?.client_connected && setup.sign_in_active);
  const anyConnected = connected.length > 0 || signedInApp;
  const hasVaults = (vaults?.length ?? 0) > 0;
  const totalNotes = vaults?.reduce((sum, vault) => sum + vault.note_count, 0) ?? 0;
  const unreachable =
    stream.connection === "reconnecting" || stream.connection === "closed" || vaultsUnreachable;

  // ---- the verdict ------------------------------------------------------
  let verdict: { tone: "ok" | "warn" | "error" | "info" | "neutral"; title: string; text?: ReactNode };
  let primary: ReactNode = null;
  if (unreachable) {
    verdict = {
      tone: "error",
      title: t.unreachableTitle,
      text: t.unreachableText,
    };
  } else if (vaultsError) {
    verdict = {
      tone: "error",
      title: t.loadErrorTitle,
      text: t.loadErrorText(vaultsError),
    };
    primary = (
      <Button variant="primary" onClick={() => setAttempt((n) => n + 1)}>
        {t.tryAgain}
      </Button>
    );
  } else if (vaults === null) {
    verdict = { tone: "neutral", title: t.connecting };
  } else if (!hasVaults) {
    verdict = {
      tone: "info",
      title: t.finishTitle,
      text: t.finishText,
    };
    primary = (
      <LinkButton variant="primary" to="/onboarding">
        {t.continueSetup}
      </LinkButton>
    );
  } else if (health.tone === "warn" || health.tone === "error") {
    verdict = {
      tone: health.tone,
      title: t.attentionTitle,
      text: t.attentionText,
    };
  } else if (health.tone === "neutral") {
    verdict = { tone: "neutral", title: t.connecting };
  } else {
    verdict = { tone: "ok", title: t.running };
    if (tokens !== null && !anyConnected) {
      verdict.text = t.connectText;
      primary = (
        <LinkButton variant="primary" to="/apps">
          {t.connectApp}
        </LinkButton>
      );
    }
  }

  const problemComponents = Object.entries(stream.health?.components ?? {}).filter(
    ([, status]) => status !== "ok",
  );
  const showCelebration =
    Boolean(funnel?.time_to_first_memory_display) &&
    dismissed !== null &&
    dismissed["first-memory"] === undefined;
  const showMoved =
    toolsMoved !== null &&
    dismissed !== null &&
    dismissed["ai-tools-moved"] !== movedSignature(toolsMoved);
  // Issue 1221: one note for tidying up: not set up, not working, or not
  // decided when. Read-only memories never hold it open.
  const tidy = tidyUpNeed(
    model,
    setup,
    vaults ? vaults.filter((vault) => vault.writable).map((vault) => vault.key) : null,
    tools,
  );
  const declineTidying = () => {
    if (!setup) return;
    setDeclining(true);
    api
      .updateSetup({ skipped: [...setup.skipped, "model"] })
      .then(setSetup)
      .catch(() => toast.show(t.dismissFailed))
      .finally(() => setDeclining(false));
  };
  // Issue 1225: while the chosen AI tool is still being checked, read the
  // list again until the check has a verdict, so a warning still comes.
  const chosenChecking =
    model?.choice === "tool" &&
    (tools?.tools.some((row) => row.tool === model.tool && row.state === "checking") ?? false);
  useEffect(() => {
    if (!chosenChecking) return;
    let cancelled = false;
    const id = window.setInterval(() => {
      api
        .aiTools()
        .then((state) => {
          if (!cancelled) setTools(state);
        })
        .catch(() => {
          // the next round asks again
        });
    }, CHECKING_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [chosenChecking]);
  const updatesValue = updatesSignature(addonUpdates);
  const showAddonUpdates =
    addonUpdates.length > 0 &&
    dismissed !== null &&
    dismissed["addon-updates"] !== updatesValue;
  const dismissNotice = (notice: NoticeKey, value: string) => {
    const before = dismissed?.[notice];
    pendingDismissals.current = { ...pendingDismissals.current, [notice]: value };
    const settle = () => {
      if (pendingDismissals.current[notice] !== value) return;
      const rest = { ...pendingDismissals.current };
      delete rest[notice];
      pendingDismissals.current = rest;
    };
    setDismissed((current) => ({ ...current, [notice]: value }));
    api
      .dismissNotice(notice, value)
      .then((answer) => {
        settle();
        // Issue #1210: a dismissal still on its way stays hidden until its
        // own answer comes, rather than this answer bringing it back.
        setDismissed({ ...answer.dismissed, ...pendingDismissals.current });
      })
      .catch(() => {
        settle();
        setDismissed((current) => {
          if (current?.[notice] !== value) return current;
          const rest = { ...current };
          if (before === undefined) delete rest[notice];
          else rest[notice] = before;
          return rest;
        });
        toast.show(t.dismissFailed);
      });
  };
  const backup = lastBackup(backups, locale);

  return (
    <div className="stack">
      <PageHeader title={t.pageTitle} />

      <section className="verdict" aria-labelledby="verdict-title">
        <div className="verdict__main">
          <VerdictIcon tone={verdict.tone} />
          <div className="grow">
            <h2 className="verdict__line" id="verdict-title">
              {verdict.title}
            </h2>
            {verdict.text ? <p className="verdict__sub">{verdict.text}</p> : null}
            {verdict.tone === "ok" && vaults ? (
              <div className="verdict__pills">
                <StatusPill tone="neutral" dot={false}>
                  {t.memoriesAndNotes(vaults.length, totalNotes)}
                </StatusPill>
                {tokens !== null ? (
                  <StatusPill tone={anyConnected ? "ok" : "neutral"}>
                    {connected.length > 0
                      ? t.appsConnected(connected.length)
                      : signedInApp
                        ? t.appConnected
                        : t.noAppYet}
                  </StatusPill>
                ) : null}
                {memory ? (
                  <StatusPill tone={memory.low ? "warn" : "neutral"} dot={memory.low}>
                    {t.memoryFree(
                      memorySize(memory.available, locale),
                      memorySize(memory.total, locale),
                    )}
                  </StatusPill>
                ) : null}
                {disk ? (
                  <StatusPill tone={disk.low ? "warn" : "neutral"} dot={disk.low}>
                    {t.diskFree(memorySize(disk.free, locale), memorySize(disk.total, locale))}
                  </StatusPill>
                ) : null}
                {toFile ? (
                  <StatusPill tone="info" title={t.toFileTitle}>
                    {t.notesToFile(toFile)}
                  </StatusPill>
                ) : null}
                {index && indexBuilding ? (
                  <StatusPill
                    tone="info"
                    title={t.indexTitle(index.notes)}
                  >
                    {t.indexPill(indexPercent(index))}
                  </StatusPill>
                ) : null}
              </div>
            ) : null}
            {problemComponents.length > 0 && (verdict.tone === "warn" || verdict.tone === "error") ? (
              <div className="verdict__details">
                <Disclosure summary={t.details}>
                  <ul>
                    {problemComponents.map(([name, status]) => (
                      <li key={name}>
                        <span className="t-mono">{name}</span>: {status}
                      </li>
                    ))}
                  </ul>
                </Disclosure>
              </div>
            ) : null}
          </div>
        </div>
        {primary ? <div className="verdict__aside">{primary}</div> : null}
      </section>

      {vaults === null && !vaultsError && !unreachable ? <LoadingState label={t.loadingOverview} /> : null}

      {setup?.restart_required ? <RestartCallout supported={setup.restart_supported} /> : null}

      {setup && setup.problems.length > 0 ? (
        <div className="stack stack--2" data-testid="start-up-problems">
          {setup.problems.map((problem) => {
            const page = setup.problem_pages?.[problem];
            return (
              <Callout
                key={problem}
                tone="warn"
                role="status"
                title={t.startUpProblem}
                actions={
                  page ? (
                    <LinkButton size="sm" variant="primary" to={page}>
                      {problemPageLabel(page, t)}
                    </LinkButton>
                  ) : undefined
                }
              >
                {problem}
              </Callout>
            );
          })}
        </div>
      ) : null}

      {toolsMoved && showMoved ? (
        <div data-testid="ai-tools-moved">
          <Callout
            tone="warn"
            title={t.movedTitle}
            actions={
              <LinkButton size="sm" variant="primary" to="/settings/ai-tools">
                {t.movedOpen}
              </LinkButton>
            }
            dismiss={{
              label: t.dismiss,
              onClick: () => dismissNotice("ai-tools-moved", movedSignature(toolsMoved)),
            }}
          >
            {t.movedText(
              toolsMoved.from_user,
              new Intl.ListFormat(locale, { type: "conjunction" }).format(
                toolsMoved.tools.map((tool) => TOOL_LABELS[tool] ?? tool),
              ),
            )}
          </Callout>
        </div>
      ) : null}

      {tidy?.kind === "model" ? (
        <div data-testid="tidy-up-model">
          <Callout
            tone="info"
            title={t.tidyTitle}
            actions={
              <>
                <LinkButton size="sm" variant="primary" to="/tidy-up">
                  {t.tidySetUp}
                </LinkButton>
                <Button size="sm" variant="plain" loading={declining} onClick={declineTidying}>
                  {t.tidyDecline}
                </Button>
              </>
            }
          >
            {t.tidyText}
          </Callout>
        </div>
      ) : null}

      {tidy?.kind === "broken" ? (
        <div data-testid="tidy-up-broken">
          <Callout
            tone="warn"
            title={t.brokenTitle}
            actions={
              <LinkButton size="sm" variant="primary" to="/tidy-up?step=model">
                {t.brokenFix}
              </LinkButton>
            }
          >
            {tidy.reason === "limit"
              ? t.brokenLimit
              : tidy.reason === "signed-out"
                ? t.brokenSignedOut(tidy.tool ?? "")
                : tidy.reason === "missing"
                  ? t.brokenMissing(tidy.tool ?? "")
                  : t.brokenUnusable(tidy.tool ?? "")}
          </Callout>
        </div>
      ) : null}

      {tidy?.kind === "when" ? (
        <div data-testid="tidy-up-when">
          <Callout
            tone="info"
            title={t.whenTitle}
            actions={
              <LinkButton size="sm" variant="primary" to="/tidy-up?step=when">
                {t.whenOpen}
              </LinkButton>
            }
          >
            {t.whenText(new Intl.ListFormat(locale, { type: "conjunction" }).format(tidy.memories))}
          </Callout>
        </div>
      ) : null}

      {memory?.low ? (
        <div data-testid="memory-low">
          <Callout
            tone="warn"
            title={t.memoryLowTitle}
            actions={
              <LinkButton size="sm" variant="primary" to="/add-ons">
                {t.memoryLowOpen}
              </LinkButton>
            }
          >
            {t.memoryLowText(
              memorySize(memory.available, locale),
              memorySize(memory.total, locale),
            )}
          </Callout>
        </div>
      ) : null}

      {disk?.low ? (
        <div data-testid="disk-low">
          <Callout tone="warn" title={t.diskLowTitle}>
            {t.diskLowText(memorySize(disk.free, locale), memorySize(disk.total, locale))}
          </Callout>
        </div>
      ) : null}

      {failingAgents.length > 0 ? (
        <div data-testid="agents-failing">
          <Callout
            tone="warn"
            title={t.agentsFailingTitle(failingAgents)}
            actions={
              <LinkButton size="sm" variant="primary" to="/agents">
                {t.agentsFailingOpen}
              </LinkButton>
            }
          >
            {t.agentsFailingText(
              new Intl.ListFormat(locale, { type: "conjunction" }).format(failingAgents),
              failingAgents.length,
            )}
          </Callout>
        </div>
      ) : null}

      {showAddonUpdates ? (
        <div data-testid="addon-updates">
          <Callout
            tone="info"
            title={t.addonUpdatesTitle(addonUpdates.length)}
            actions={
              <LinkButton size="sm" variant="primary" to="/add-ons">
                {t.addonUpdatesOpen}
              </LinkButton>
            }
            dismiss={{
              label: t.dismiss,
              onClick: () => dismissNotice("addon-updates", updatesValue),
            }}
          >
            {t.addonUpdatesText(
              new Intl.ListFormat(locale, { type: "conjunction" }).format(
                addonUpdates.map((addon) => addon.name),
              ),
            )}
          </Callout>
        </div>
      ) : null}

      {showCelebration ? (
        <div data-testid="first-memory-celebration">
          <Callout
            tone="ok"
            title={t.celebrationTitle(spokenDuration(funnel?.time_to_first_memory_display ?? "", locale))}
            dismiss={{ label: t.dismiss, onClick: () => dismissNotice("first-memory", "1") }}
          >
            {t.celebrationText}
          </Callout>
        </div>
      ) : null}

      {hasVaults ? (
        <div className="overview-cards">
          <Card>
            <CardHeader
              title={t.cardMemories}
              actions={
                toFile ? (
                  <StatusPill tone="info" title={t.toFileTitle}>
                    {t.toFile(toFile)}
                  </StatusPill>
                ) : undefined
              }
            />
            {(vaults ?? []).slice(0, 3).map((vault) => (
              <ListRow
                key={vault.key}
                icon={<VaultsIcon className="icon" />}
                title={vault.key}
                description={t.notesCount(vault.note_count)}
              />
            ))}
            <div className="card__foot">
              <Link to="/memories">{t.openMemories}</Link>
            </div>
          </Card>

          <Card>
            <CardHeader
              title={t.cardApps}
              actions={
                // With only "Apps that sign in" the row's own pill says
                // "Connected"; a count can't be given (the hub keeps no
                // number of them), so the header stays empty instead of
                // repeating the word.
                tokens !== null && !signedInApp ? (
                  <span className="t-meta">{t.nConnected(connected.length)}</span>
                ) : undefined
              }
            />
            {tokens === null && tokensError ? (
              <CardBody>
                <ErrorState
                  title={t.appsFailed}
                  details={tokensError}
                  onRetry={() => setAttempt((n) => n + 1)}
                />
              </CardBody>
            ) : tokens === null ? (
              <InlineEmpty>{t.loading}</InlineEmpty>
            ) : activeTokens.length === 0 && !signedInApp ? (
              <InlineEmpty>{t.noAppConnected}</InlineEmpty>
            ) : (
              <>
                {signedInApp ? (
                  <ListRow
                    icon={<ClientsIcon className="icon" />}
                    title={t.appsThatSignIn}
                    description={t.withAccount}
                    trailing={<StatusPill tone="ok">{t.connectedWord}</StatusPill>}
                  />
                ) : null}
                {activeTokens.slice(0, 3).map((token) => (
                  <ListRow
                    key={token.id}
                    icon={<ClientsIcon className="icon" />}
                    title={token.name}
                    description={
                      token.last_used_at ? (
                        <span title={exactTime(token.last_used_at, locale)}>
                          {t.lastRequest(timeAgo(token.last_used_at, undefined, locale))}
                        </span>
                      ) : undefined
                    }
                    trailing={
                      token.last_used_at ? (
                        <StatusPill tone="ok">{t.connectedWord}</StatusPill>
                      ) : (
                        <StatusPill tone="info">{t.waitingFirstUse}</StatusPill>
                      )
                    }
                  />
                ))}
              </>
            )}
            <div className="card__foot">
              <Link to="/apps">{t.openApps}</Link>
            </div>
          </Card>

          <Card>
            <CardHeader
              title={t.cardBackup}
              actions={
                backup.tone === "ok" ? (
                  <StatusPill tone="ok">{t.backedUp}</StatusPill>
                ) : backup.tone === "error" ? (
                  <StatusPill tone="error">{t.failed}</StatusPill>
                ) : backup.tone === "warn" ? (
                  <StatusPill tone="warn">{t.needsSignIn}</StatusPill>
                ) : undefined
              }
            />
            <InlineEmpty>{backup.line}</InlineEmpty>
            <div className="card__foot">
              <Link to="/settings/backups">{t.openBackups}</Link>
            </div>
          </Card>
        </div>
      ) : null}

      {/* Nothing to say about activity while palaia can't be read: an
          empty feed there would claim "nothing happened". */}
      {unreachable || vaultsError ? null : (
        <Card>
          <CardHeader
            title={t.activity}
            actions={
              stream.connection === "open" ? (
                <StatusPill tone="ok" title={t.liveTitle}>
                  {t.live}
                </StatusPill>
              ) : undefined
            }
          />
          {feed.length === 0 ? (
            <InlineEmpty>{t.noActivity}</InlineEmpty>
          ) : (
            <ul className="feed" aria-label={t.recentActivity}>
              {feed.map((item) => (
                <li className="feed__item" key={item.key}>
                  <span className="feed__mark" aria-hidden="true">
                    <ExplorerIcon className="icon" />
                  </span>
                  <div className="grow">
                    <p className="feed__text">
                      {item.actor ? (
                        <>
                          {item.actor} {item.verbWithActor} <strong>{item.title}</strong>
                        </>
                      ) : (
                        <>
                          {item.verb} <strong>{item.title}</strong>
                        </>
                      )}
                    </p>
                    <p className="feed__meta t-meta">
                      {[item.vault, item.at !== null ? timeAgo(item.at, undefined, locale) : null].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
