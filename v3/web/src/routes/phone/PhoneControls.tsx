/**
 * palaia's Phone add-on (issue 1316): a voice chat in ChatGPT, tested with a
 * phone on the same server, in three steps (audio check, ChatGPT, test
 * call). The dashboard draws all of it from the add-on's checked snapshots;
 * ChatGPT's own window opens below, on a connection of its own, only when the
 * person asks for it.
 */
import {
  type FocusEvent,
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardFoot,
  CardHeader,
  Disclosure,
  StatusPill,
  type StatusTone,
} from "../../components";
import { api, type AddonMemory } from "../../lib/api/client";
import { memorySize } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import {
  ArrowRightIcon,
  CheckIcon,
  MicrophoneIcon,
  PhoneIcon,
  SpeakerIcon,
  StopIcon,
  WarningIcon,
} from "../../shell/icons";
import { AddonScreenViewer, type ScreenViewerHandle } from "../AddonScreenViewer";
import { phoneMessages, phoneRouteMessages, phoneSceneMessages } from "./PhoneControls.messages";
import {
  CALL_MS,
  LEVEL_MAX,
  type PhoneAction,
  type PhoneRoute,
  type PhoneScene,
  type PhoneSnapshot,
} from "./protocol";
import { usePhoneControl } from "./usePhoneControl";
import "./phone.css";

const STEPS = ["stepAudio", "stepChat", "stepCall"] as const;

/** The button's words in `phoneMessages`, by what it does. */
type ButtonText = "check" | "openChat" | "call" | "stop" | "again" | "testAgain" | "checkLink";

interface Page {
  /** Index in `STEPS`. */
  step: number;
  /** The one next thing to do: a command, or showing ChatGPT. */
  next?: { action: PhoneAction; text: ButtonText } | "chat";
  problem?: true;
}

const CHECK = { action: "check", text: "check" } as const;
const OPEN = { action: "firefox", text: "openChat" } as const;
const STOP = { action: "stop", text: "stop" } as const;
const AGAIN = { action: "call", text: "again" } as const;

const PAGES: Record<PhoneScene, Page> = {
  first: { step: 0, next: CHECK },
  checking: { step: 0 },
  out: { step: 0 },
  in: { step: 0 },
  sip: { step: 0 },
  muted_device: { step: 0, next: CHECK, problem: true },
  failed: { step: 0, next: CHECK, problem: true },
  sip_failed: { step: 0, next: CHECK, problem: true },
  login: { step: 1, next: OPEN },
  browser_failed: { step: 1, next: OPEN, problem: true },
  voice: { step: 1, next: "chat" },
  mute: { step: 1, next: "chat", problem: true },
  extra: { step: 1, next: "chat", problem: true },
  devices: { step: 1, next: "chat", problem: true },
  ready: { step: 2, next: { action: "call", text: "call" } },
  starting: { step: 2, next: STOP },
  live: { step: 2, next: STOP },
  stopping: { step: 2 },
  stopped: { step: 2, next: AGAIN },
  done: { step: 2, next: { action: "call", text: "testAgain" } },
  silent: { step: 2, next: AGAIN, problem: true },
  brief: { step: 2, next: AGAIN, problem: true },
  drop: {
    step: 2,
    next: { action: "retry", text: "checkLink" },
    problem: true,
  },
  loss: { step: 2, next: AGAIN, problem: true },
  connection: { step: 2, next: AGAIN, problem: true },
};

/** Nothing to act on: plain text, not a pill (system.md §0). */
const QUIET_ROUTES: readonly PhoneRoute[] = ["waiting", "ended"];
const ROUTE_TONE: Record<PhoneRoute, StatusTone> = {
  waiting: "neutral",
  ended: "neutral",
  tone: "info",
  checked: "ok",
  active: "ok",
  sent: "ok",
  signal: "ok",
  received: "ok",
  inactive: "warn",
  check: "warn",
  brief: "warn",
  silent: "warn",
  drop: "error",
  loss: "error",
};

const ACTION_ICON: Partial<Record<PhoneAction, typeof PhoneIcon>> = {
  check: SpeakerIcon,
  call: PhoneIcon,
  stop: StopIcon,
};

/** One bar per level around the middle of a 400 × 44 box. */
function bars(levels: readonly number[]): string {
  return levels
    .map((level, i) => {
      const half = Math.round((level * 19) / LEVEL_MAX) + 1;
      return `M${2 + i * 4} ${22 - half}v${2 * half}`;
    })
    .join("");
}

export function PhoneControls({
  path,
  upstreamKey,
  onNoControls,
}: {
  /** The installed add-on, to read what memory it uses. */
  upstreamKey?: string;
  /** The add-on's screen address, from `addonScreenPath`. */
  path: string;
  /** The installed image has no controls: show its own screen instead. */
  onNoControls: () => void;
}) {
  const t = useMessages(phoneMessages);
  const { link, browserShown, send, showBrowser, reconnect } = usePhoneControl(path, onNoControls);
  const memory = useAddonMemory(upstreamKey, browserShown);

  const { root, focusProps } = useKeptFocus(
    link.kind === "ready" ? `${link.snapshot.scene} ${browserShown}` : link.kind,
  );

  let view: ReactNode;
  if (link.kind === "closed") {
    view = (
      <Callout
        tone="error"
        role="status"
        title={t.closedTitle}
        actions={
          <Button size="sm" data-keeps-focus onClick={reconnect}>
            {t.connectAgain}
          </Button>
        }
      >
        {link.reason}
        {link.duringCall ? ` ${t.keepsGoing}` : null}
      </Callout>
    );
  } else if (link.kind === "connecting") {
    view = (
      <p
        className="addons-screen__status phone-focus"
        role="status"
        aria-live="polite"
        tabIndex={-1}
        data-keeps-focus
      >
        {t.connecting}
      </p>
    );
  } else {
    view = (
      <PhoneTest
        path={path}
        memory={memory}
        snapshot={link.snapshot}
        browserShown={browserShown}
        send={send}
        showBrowser={showBrowser}
      />
    );
  }
  return (
    <div ref={root} {...focusProps}>
      {view}
    </div>
  );
}

/** Steps come and go by themselves here, with the button that has the
 * keyboard. It then moves to what replaced it (`data-keeps-focus`) instead of
 * starting over at the top of the page. `view` names what is shown. */
function useKeptFocus(view: string) {
  const root = useRef<HTMLDivElement>(null);
  const inside = useRef(false);
  useLayoutEffect(() => {
    if (!inside.current || document.activeElement !== document.body) return;
    root.current?.querySelector<HTMLElement>("[data-keeps-focus]")?.focus({ preventScroll: true });
  }, [view]);
  const focusProps = {
    onFocus: () => {
      inside.current = true;
    },
    onBlur: (event: FocusEvent) => {
      // Removing the focused button may also report a blur, but to nowhere.
      if (event.relatedTarget) inside.current = false;
    },
  };
  return { root, focusProps };
}

function PhoneTest({
  path,
  memory,
  snapshot,
  browserShown,
  send,
  showBrowser,
}: {
  path: string;
  memory: PhoneMemory | null;
  snapshot: PhoneSnapshot;
  browserShown: boolean;
  send: (action: PhoneAction) => void;
  showBrowser: (shown: boolean) => void;
}) {
  const t = useMessages(phoneMessages);
  const scenes = useMessages(phoneSceneMessages);
  const titleId = useId();
  const chatButton = useRef<HTMLButtonElement>(null);
  const chat = useRef<ChatHandle>(null);
  const { scene, actions } = snapshot;
  const page = PAGES[scene];
  const [title, text] = scenes[scene];
  const testCard = useRef<HTMLDivElement>(null);
  // An image from before 0.0.1-beta.5 opens the browser only once. A newer one
  // takes no second command while it restarts the browser.
  const canRestart = snapshot.browser && actions.includes("firefox");
  const [restarts, setRestarts] = useState(false);
  if (canRestart && !restarts) setRestarts(true);

  const toChat = () => {
    if (browserShown) chat.current?.focus();
    else showBrowser(true);
  };
  const hideChat = () => {
    showBrowser(false);
    chatButton.current?.focus();
  };

  let next: ReactNode = null;
  if (page.next === "chat") {
    next = (
      <Button
        ref={chatButton}
        // Shown, its window says what to do; this only leads back to it.
        variant={browserShown ? "plain" : "primary"}
        aria-disabled={!snapshot.browser || undefined}
        onClick={toChat}
      >
        {browserShown ? t.toChat : t.showChat}
        <ArrowRightIcon className="icon" />
      </Button>
    );
  } else if (page.next) {
    const { action, text: label } = page.next;
    const Icon = ACTION_ICON[action];
    next = (
      <Button
        variant={action === "stop" ? "destructive" : "primary"}
        aria-disabled={!actions.includes(action) || undefined}
        onClick={() => send(action)}
      >
        {Icon ? <Icon className="icon" /> : null}
        {t[label]}
      </Button>
    );
  }

  return (
    <div className="stack stack--4">
      <div ref={testCard} className="phone-test">
        <Card role="region" aria-labelledby={titleId}>
          <CardBody className="stack">
            <ol className="phone-steps" aria-label={t.steps}>
              {STEPS.map((step, i) => {
                const done = scene === "done" || page.step > i;
                const current = !done && page.step === i;
                return (
                  <li
                    key={step}
                    className={`phone-steps__step${done ? " phone-steps__step--done" : ""}`}
                    aria-current={current ? "step" : undefined}
                  >
                    <span className="phone-steps__mark" aria-hidden="true">
                      {done ? <CheckIcon className="icon--sm" /> : i + 1}
                    </span>
                    <span>
                      {t[step]}
                      {done ? <span className="sr-only">{t.stepDone}</span> : null}
                    </span>
                  </li>
                );
              })}
            </ol>
            <div className="stack stack--1">
              <div className="row row--between">
                <h2 id={titleId} className="phone-title phone-focus" tabIndex={-1} data-keeps-focus>
                  {page.problem ? <WarningIcon className="phone-title__problem" /> : null}
                  <span aria-live="polite">{title}</span>
                </h2>
                {scene === "live" ? (
                  <span className="phone-timer" role="timer">
                    {t.timeLeft(Math.ceil(snapshot.remainingMs / 1000))}
                  </span>
                ) : null}
              </div>
              <p className="t-lead">{text}</p>
            </div>
            {scene === "live" ? (
              <progress
                className="phone-progress"
                aria-label={t.progress}
                max={CALL_MS}
                value={CALL_MS - snapshot.remainingMs}
              />
            ) : null}
            <div className="phone-routes">
              <Route
                icon={<MicrophoneIcon />}
                name={t.toChatGpt}
                what={t.testTone}
                route={snapshot.routes[0]}
                levels={snapshot.levels[0]}
              />
              <Route
                icon={<SpeakerIcon />}
                name={t.toPhone}
                what={t.answer}
                route={snapshot.routes[1]}
                levels={snapshot.levels[1]}
              />
              {snapshot.packets > 0 || scene === "live" ? (
                <p className="phone-packets">{t.packets(snapshot.packets, snapshot.active)}</p>
              ) : null}
            </div>
            <div className="phone-actions">
              {next}
              {snapshot.browser && page.next !== "chat" ? (
                <Button ref={chatButton} variant="plain" onClick={toChat}>
                  {browserShown ? t.toChat : t.showChat}
                </Button>
              ) : null}
              {!snapshot.browser && page.next !== CHECK && actions.includes("check") ? (
                <Button variant="plain" onClick={() => send("check")}>
                  {t.checkAgain}
                </Button>
              ) : null}
            </div>
            <Disclosure summary={t.details} section>
              <dl className="phone-facts">
                {t.factNames.map((name, i) => (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{t.factValues[i]}</dd>
                  </div>
                ))}
              </dl>
              {actions.includes("chromium") ? (
                <div className="stack stack--2">
                  <p>{t.chromiumText}</p>
                  <div>
                    <Button size="sm" onClick={() => send("chromium")}>
                      {t.chromium}
                    </Button>
                  </div>
                </div>
              ) : null}
            </Disclosure>
          </CardBody>
          <CardFoot>
            <p className="t-sm t-muted">{t.privacy}</p>
          </CardFoot>
        </Card>
      </div>
      {browserShown ? (
        <Chat
          ref={chat}
          path={path}
          scene={scene}
          memory={memory}
          onCall={() => {
            void testCard.current?.scrollIntoView?.({ block: "start" });
            testCard.current?.querySelector<HTMLElement>("[data-keeps-focus]")?.focus({
              preventScroll: true,
            });
          }}
          onRestart={canRestart || (restarts && scene === "voice") ? () => send("firefox") : undefined}
          restarting={!canRestart}
          onHide={hideChat}
        />
      ) : null}
    </div>
  );
}

/** One direction of the audio: where it goes, its levels and its state. */
function Route({
  icon,
  name,
  what,
  route,
  levels,
}: {
  icon: ReactNode;
  name: string;
  what: string;
  route: PhoneRoute;
  levels: readonly number[];
}) {
  const t = useMessages(phoneMessages);
  const words = useMessages(phoneRouteMessages);
  const peak = Math.round((Math.max(...levels) * 100) / LEVEL_MAX);
  return (
    <div className="phone-route" role="group" aria-label={name}>
      <span className="phone-route__icon">{icon}</span>
      <div className="phone-route__name">
        <span className="t-strong">{name}</span>
        <span className="t-sm t-muted">{peak > 0 ? t.peak(what, peak) : what}</span>
      </div>
      <svg
        className={`phone-route__levels${peak > 0 ? "" : " phone-route__levels--quiet"}`}
        viewBox="0 0 400 44"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path d={bars(levels)} />
      </svg>
      <span className="phone-route__state">
        {QUIET_ROUTES.includes(route) ? (
          <span className="t-sm t-muted">{words[route]}</span>
        ) : (
          <StatusPill tone={ROUTE_TONE[route]}>{words[route]}</StatusPill>
        )}
      </span>
    </div>
  );
}

/** What to do in ChatGPT's window, right above it: the test's own card is
 * out of sight while the window is shown. */
function ChatHint({ scene, onCall }: { scene: PhoneScene; onCall: () => void }) {
  const t = useMessages(phoneMessages);
  const scenes = useMessages(phoneSceneMessages);
  if (scene === "voice") {
    return (
      <div className="stack stack--2">
        <ol className="phone-todo">
          {t.chatSteps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
        <p className="t-sm t-muted">{t.chatThen}</p>
      </div>
    );
  }
  if (scene === "ready") {
    return (
      <div className="row row--between">
        <p>{t.chatReady}</p>
        <Button size="sm" variant="primary" onClick={onCall}>
          {t.toCall}
        </Button>
      </div>
    );
  }
  if (PAGES[scene].next === "chat") {
    const [title, text] = scenes[scene];
    return (
      <p>
        <span className="t-strong">{title}.</span> {text}
      </p>
    );
  }
  return <p className="t-sm t-muted">{t.keepsRunning}</p>;
}

/** How often the add-on's memory is read while ChatGPT is shown. */
const MEMORY_MS = 15_000;

/** How long it is worth saying that the memory ran out. */
const RAN_OUT_MS = 10 * 60_000;

interface PhoneMemory extends AddonMemory {
  justRanOut: boolean;
}

/** What the add-on uses of its memory; `null` while nobody can say. */
function useAddonMemory(upstreamKey: string | undefined, follow: boolean): PhoneMemory | null {
  const [memory, setMemory] = useState<PhoneMemory | null>(null);
  useEffect(() => {
    if (!upstreamKey || !follow) return;
    let cancelled = false;
    const read = () => {
      api
        .memoryUse()
        .then((use) => {
          if (cancelled) return;
          const found = use.addons?.find((addon) => addon.upstream_key === upstreamKey);
          const at = found?.ran_out_at;
          setMemory(
            found ? { ...found, justRanOut: !!at && Date.now() - at * 1000 < RAN_OUT_MS } : null,
          );
        })
        .catch(() => undefined);
    };
    read();
    const timer = window.setInterval(read, MEMORY_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [upstreamKey, follow]);
  return memory;
}

interface ChatHandle {
  focus: () => void;
}

/** ChatGPT's window. Hiding it closes this connection and nothing else. */
function Chat({
  path,
  scene,
  memory,
  onCall,
  onRestart,
  restarting,
  onHide,
  ref,
}: {
  path: string;
  scene: PhoneScene;
  memory: PhoneMemory | null;
  /** Goes to the test call, above this window. */
  onCall: () => void;
  onRestart?: () => void;
  restarting: boolean;
  onHide: () => void;
  ref: Ref<ChatHandle>;
}) {
  const t = useMessages(phoneMessages);
  const locale = useLocale();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const hide = useRef<HTMLButtonElement>(null);
  const viewer = useRef<ScreenViewerHandle>(null);

  const intoView = useCallback(() => {
    // Newer browsers answer with a promise, which is nobody's cleanup function.
    void box.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  useImperativeHandle(
    ref,
    () => ({
      focus: () => {
        intoView();
        viewer.current?.focus();
      },
    }),
    [intoView],
  );
  useEffect(() => intoView(), [intoView]);

  // The picture takes every key, Tab too, so one key has to lead out of it.
  const leave = (event: KeyboardEvent) => {
    if (event.key !== "F6") return;
    event.preventDefault();
    event.stopPropagation();
    hide.current?.focus();
  };

  return (
    <div ref={box} className="phone-chat">
      <Card role="region" aria-labelledby={titleId}>
        <CardHeader
          title={t.chatTitle}
          titleId={titleId}
          actions={
            <div className="row row--wrap">
              {onRestart ? (
                <Button size="sm" aria-disabled={restarting || undefined} onClick={onRestart}>
                  {restarting ? t.restarting : t.restartChat}
                </Button>
              ) : null}
              <Button ref={hide} size="sm" onClick={onHide}>
                {t.hideChat}
              </Button>
            </div>
          }
        />
        <CardBody className="stack stack--3">
          <ChatHint scene={scene} onCall={onCall} />
          {memory?.high ? (
            <Callout tone="warn" title={t.memoryTitle}>
              {t.memoryFull(memorySize(memory.used, locale), memorySize(memory.limit, locale))}
            </Callout>
          ) : memory?.justRanOut ? (
            <Callout tone="warn" title={t.memoryRanOutTitle}>
              {t.memoryRanOut}
            </Callout>
          ) : null}
          <div className="stack stack--3" onKeyDownCapture={leave}>
            <AddonScreenViewer ref={viewer} path={path} label={t.chatLabel} />
          </div>
          {onRestart ? <p className="t-sm t-muted">{t.restartHint}</p> : null}
          <p className="phone-leave">{t.leave}</p>
        </CardBody>
      </Card>
    </div>
  );
}
