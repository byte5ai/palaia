/**
 * The screen of a container add-on (issue 493) — today the managed
 * browser's: the owner signs in to the sites their AI apps should use, and
 * the browser keeps those sign-ins.
 *
 * The VNC client is noVNC, bundled into this build. The hub relays only the
 * VNC byte stream from the add-on (`palaia_hub.market.screen`); nothing the
 * add-on serves runs on the dashboard's origin. The WebSocket opens only
 * with a one-time ticket fetched just before (`POST /api/ws-tickets`), which
 * another site's page cannot get.
 */
import RFB from "@novnc/novnc";
import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

import { Button, Callout, LinkButton, PageHeader } from "../components";
import { addonScreenPath, api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useMessages } from "../lib/i18n";
import { addonScreenMessages, closeReason } from "./AddonScreen.messages";
import "./addons.css";

type ScreenState =
  | { kind: "connecting" }
  | { kind: "connected" }
  | { kind: "closed"; reason: string };

/** `ws://` or `wss://`, the same host the dashboard came from. */
function socketUrl(path: string, ticket: string): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}${path}?ticket=${encodeURIComponent(ticket)}`;
}

export function AddonScreen() {
  const t = useMessages(addonScreenMessages);
  const { key = "" } = useParams();
  const target = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<ScreenState>({ kind: "connecting" });
  const [attempt, setAttempt] = useState(0);
  const [name, setName] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listInstalledAddons()
      .then((list) => {
        if (!cancelled) setName(list.find((addon) => addon.upstream_key === key)?.name ?? null);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [key]);

  useEffect(() => {
    let cancelled = false;
    let rfb: RFB | null = null;
    const path = addonScreenPath(key);
    void (async () => {
      let ticket: string;
      try {
        ticket = (await api.issueWebSocketTicket(path)).ticket;
      } catch (err) {
        if (!cancelled) setState({ kind: "closed", reason: describeApiError(err) });
        return;
      }
      if (cancelled || !target.current) return;
      const socket = new WebSocket(socketUrl(path, ticket));
      socket.addEventListener("close", (event) => {
        if (!cancelled) setState({ kind: "closed", reason: closeReason(event, t) });
      });
      rfb = new RFB(target.current, socket, { shared: true });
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
      rfb?.disconnect();
    };
  }, [key, attempt, t]);

  const title = name ? t.title(name) : t.untitled;
  return (
    <>
      <PageHeader
        title={title}
        description={t.description}
        back={{ to: "/add-ons", label: t.back }}
        actions={
          <LinkButton to="/add-ons" variant="secondary">
            {t.done}
          </LinkButton>
        }
      />
      {state.kind === "closed" ? (
        <Callout
          tone="error"
          role="status"
          title={t.closedTitle}
          actions={
            <Button
              size="sm"
              onClick={() => {
                setState({ kind: "connecting" });
                setAttempt((n) => n + 1);
              }}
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
        aria-label={name ? t.screenLabel(name) : t.untitled}
        role="application"
      />
    </>
  );
}
