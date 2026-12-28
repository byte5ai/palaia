/**
 * The control connection to palaia's Phone add-on (issue 1316): one ticketed
 * WebSocket that says `palaia.phone/v1` and then reads snapshots and sends
 * commands. The test and ChatGPT's browser belong to the add-on: leaving the
 * page, a lost connection or a hidden browser never ends them.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { CLOSE_ENDED, closeReason } from "../AddonScreen.messages";
import { openAddonSocket } from "../addonSocket";
import { phoneMessages } from "./PhoneControls.messages";
import {
  parsePhoneSnapshot,
  PHONE_PROTOCOL,
  type PhoneAction,
  phoneCommand,
  type PhoneScene,
  type PhoneSnapshot,
} from "./protocol";

/** How long the add-on may take for its first answer. The hub itself gives
 * up on reaching it after 10 s and says so. */
const ANSWER_MS = 15_000;
/** How long after its screen's greeting. That greeting can cross the request
 * for the controls; an image without them sends nothing else. */
const AFTER_GREETING_MS = 4_000;
/** How long a step the add-on ends by itself may last, a test call of ten
 * seconds included. After this, the add-on hangs. */
const STEP_MS = 60_000;
const PASSING: readonly PhoneScene[] = [
  "checking",
  "out",
  "in",
  "sip",
  "starting",
  "live",
  "stopping",
];
/** How long a command waits for the change it asks for. */
const COMMAND_MS = 2_000;

interface Sent {
  action: PhoneAction;
  revision: number;
}

export interface PhoneState {
  link:
    | { kind: "connecting" }
    | { kind: "ready"; snapshot: PhoneSnapshot }
    | { kind: "closed"; reason: string; duringCall: boolean };
  /** Whether ChatGPT's browser is shown, on a connection of its own. */
  browserShown: boolean;
  /** The command that has not changed anything yet. */
  sent: Sent | null;
}

export type PhoneEvent =
  | { type: "connect" }
  | { type: "snapshot"; snapshot: PhoneSnapshot }
  | { type: "closed"; reason: string }
  | { type: "sent"; sent: Sent }
  | { type: "unanswered"; sent: Sent }
  | { type: "show"; shown: boolean };

export const INITIAL_PHONE_STATE: PhoneState = {
  link: { kind: "connecting" },
  browserShown: false,
  sent: null,
};

export function phoneReducer(state: PhoneState, event: PhoneEvent): PhoneState {
  switch (event.type) {
    case "connect":
      return INITIAL_PHONE_STATE;
    case "closed": {
      const scene = state.link.kind === "ready" ? state.link.snapshot.scene : null;
      const duringCall = scene === "starting" || scene === "live";
      return {
        ...INITIAL_PHONE_STATE,
        link: { kind: "closed", reason: event.reason, duringCall },
      };
    }
    case "snapshot": {
      const { snapshot } = event;
      const { sent } = state;
      const answered = sent !== null && snapshot.revision !== sent.revision;
      // "Open ChatGPT" shows the browser once it runs. A command the add-on
      // passed over (another view was faster) shows nothing later on.
      const opened = answered && (sent.action === "firefox" || sent.action === "chromium");
      return {
        link: { kind: "ready", snapshot },
        browserShown: snapshot.browser && (state.browserShown || opened),
        sent: answered ? null : sent,
      };
    }
    case "sent":
      return { ...state, sent: event.sent };
    case "unanswered":
      return state.sent === event.sent ? { ...state, sent: null } : state;
    case "show":
      return {
        ...state,
        browserShown:
          event.shown && state.link.kind === "ready" && state.link.snapshot.browser,
      };
  }
}

export function usePhoneControl(path: string, onNoControls: () => void) {
  const t = useMessages(phoneMessages);
  const locale = useLocale();
  const [state, dispatch] = useReducer(phoneReducer, INITIAL_PHONE_STATE);
  const [attempt, setAttempt] = useState(0);
  const channel = useRef<WebSocket | null>(null);
  const unanswered = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    let over = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let socket: WebSocket | null = null;
    let answers = false; // it has sent a snapshot
    let revision = -1; // of the last snapshot
    let greeted = false; // it has sent something of its screen

    function end(then?: () => void) {
      if (over) return;
      over = true;
      clearTimeout(timer);
      clearTimeout(unanswered.current);
      channel.current = null;
      socket?.close();
      then?.();
    }
    const close = (reason: string) => end(() => dispatch({ type: "closed", reason }));
    const giveUpAfter = (ms: number, then: () => void) => {
      clearTimeout(timer);
      timer = setTimeout(then, ms);
    };

    void (async () => {
      try {
        socket = await openAddonSocket(path);
      } catch (err) {
        close(describeApiError(err, locale));
        return;
      }
      if (over) {
        socket.close();
        return;
      }
      const ws = socket;
      channel.current = ws;
      giveUpAfter(ANSWER_MS, () => close(t.lost));
      ws.addEventListener("open", () => {
        if (!over) ws.send(PHONE_PROTOCOL);
      });
      ws.addEventListener("message", (event: MessageEvent<unknown>) => {
        if (over) return;
        if (typeof event.data !== "string") {
          if (!answers && !greeted) giveUpAfter(AFTER_GREETING_MS, () => end(onNoControls));
          greeted = true;
          return;
        }
        const snapshot = parsePhoneSnapshot(event.data);
        if (snapshot) {
          // Only another step is progress: the same one can be sent for ever.
          if (!answers || snapshot.revision !== revision) {
            clearTimeout(timer);
            if (PASSING.includes(snapshot.scene)) giveUpAfter(STEP_MS, () => close(t.lost));
          }
          answers = true;
          revision = snapshot.revision;
          dispatch({ type: "snapshot", snapshot });
        } else if (answers) {
          close(t.unreadable);
        } else {
          // Another version of the protocol: its own screen works as before.
          end(onNoControls);
        }
      });
      ws.addEventListener("close", (event) => {
        // An image without the controls ends a connection that starts with text.
        if (!answers && (greeted || event.code === CLOSE_ENDED)) end(onNoControls);
        else close(closeReason(event, t));
      });
    })();
    return () => end();
  }, [path, attempt, t, locale, onNoControls]);

  const { link, sent } = state;
  const send = useCallback(
    (action: PhoneAction) => {
      const ws = channel.current;
      if (link.kind !== "ready" || ws?.readyState !== 1 /* open */) return;
      const { actions, revision } = link.snapshot;
      // One command per state: a second click must not reach the next one.
      if (sent !== null || !actions.includes(action)) return;
      const command = { action, revision };
      ws.send(phoneCommand(action, revision));
      dispatch({ type: "sent", sent: command });
      clearTimeout(unanswered.current);
      unanswered.current = setTimeout(
        () => dispatch({ type: "unanswered", sent: command }),
        COMMAND_MS,
      );
    },
    [link, sent],
  );
  const showBrowser = useCallback(
    (shown: boolean) => dispatch({ type: "show", shown }),
    [],
  );
  const reconnect = useCallback(() => {
    dispatch({ type: "connect" });
    setAttempt((n) => n + 1);
  }, []);

  return { link, browserShown: state.browserShown, send, showBrowser, reconnect };
}
