/**
 * What an add-on draws on its own screen (issue 493), shown with noVNC. It
 * opens its own ticketed WebSocket while it is mounted and closes only that
 * one when it goes.
 */
import RFB from "@novnc/novnc";
import { type Ref, useEffect, useImperativeHandle, useRef, useState } from "react";

import { Button, Callout } from "../components";
import { describeApiError } from "../lib/errors";
import { useLocale, useMessages } from "../lib/i18n";
import { addonScreenMessages, closeReason } from "./AddonScreen.messages";
import { openAddonSocket } from "./addonSocket";
import "./addons.css";

type ScreenState =
  | { kind: "connecting" }
  | { kind: "connected" }
  | { kind: "closed"; reason: string };

export interface ScreenViewerHandle {
  /** Sends the keyboard to the add-on's screen. */
  focus: () => void;
}

export function AddonScreenViewer({
  path,
  label,
  onReconnect,
  ref,
}: {
  /** The screen's address, from `addonScreenPath`. */
  path: string;
  /** What a screen reader calls the picture. */
  label: string;
  /** "Connect again" does this instead of opening the same screen again. */
  onReconnect?: () => void;
  ref?: Ref<ScreenViewerHandle>;
}) {
  const t = useMessages(addonScreenMessages);
  const locale = useLocale();
  const target = useRef<HTMLDivElement>(null);
  const client = useRef<RFB | null>(null);
  const [state, setState] = useState<ScreenState>({ kind: "connecting" });
  const [attempt, setAttempt] = useState(0);

  useImperativeHandle(ref, () => ({ focus: () => client.current?.focus() }), []);

  useEffect(() => {
    let cancelled = false;
    let rfb: RFB | null = null;
    void (async () => {
      let socket: WebSocket;
      try {
        socket = await openAddonSocket(path);
      } catch (err) {
        if (!cancelled) setState({ kind: "closed", reason: describeApiError(err, locale) });
        return;
      }
      if (cancelled || !target.current) {
        socket.close();
        return;
      }
      socket.addEventListener("close", (event) => {
        if (!cancelled) setState({ kind: "closed", reason: closeReason(event, t) });
      });
      rfb = new RFB(target.current, socket, { shared: true });
      client.current = rfb;
      rfb.scaleViewport = true;
      rfb.focusOnClick = true;
      rfb.addEventListener("connect", () => {
        if (cancelled) return;
        setState({ kind: "connected" });
        rfb?.focus();
      });
    })();
    return () => {
      cancelled = true;
      client.current = null;
      rfb?.disconnect();
    };
  }, [path, attempt, t, locale]);

  return (
    <>
      {state.kind === "closed" ? (
        <Callout
          tone="error"
          role="status"
          title={t.closedTitle}
          actions={
            <Button
              size="sm"
              onClick={
                onReconnect ??
                (() => {
                  setState({ kind: "connecting" });
                  setAttempt((n) => n + 1);
                })
              }
            >
              {t.connectAgain}
            </Button>
          }
        >
          {state.reason}
        </Callout>
      ) : null}
      {state.kind === "connecting" ? (
        <p className="addons-screen__status" role="status" aria-live="polite">
          {t.connecting}
        </p>
      ) : null}
      <div
        ref={target}
        className="addons-screen"
        data-state={state.kind}
        aria-label={label}
        role="application"
      />
    </>
  );
}
