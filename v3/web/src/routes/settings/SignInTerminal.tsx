/**
 * The sign-in panel of Settings › AI tools (SPEC-701 "Install and sign in
 * from the dashboard"): the tool's own sign-in command, running on the
 * palaia server, shown in a small terminal. What it prints arrives as raw
 * bytes over a WebSocket; what the person types goes back as input.
 *
 * Above the terminal, the links it shows become buttons and a device code
 * is shown large with a copy button — both read from the terminal's screen
 * in this browser, never stored (no localStorage) and never sent anywhere.
 *
 * The panel ends on the tool's exit, when the connection closes, or after
 * 15 minutes at the latest; the parent then reads the tools' state again.
 */
import "@xterm/xterm/css/xterm.css";

import { Terminal } from "@xterm/xterm";
import { type MouseEvent, useEffect, useRef, useState } from "react";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import type { AiToolName } from "../../lib/api/client";
import { aiToolTerminalPath, api } from "../../lib/api/client";
import { nearbyCode } from "../../lib/clipboard";
import { useLocale, useMessages } from "../../lib/i18n";
import { findDeviceCode, findLinks } from "../../lib/terminalText";
import { useCopy } from "../../lib/useCopy";
import { CopyIcon, LinkIcon } from "../../shell/icons";
import { signInMessages } from "./AiTools.messages";
import { aiToolError, aiToolErrorText } from "./aiToolErrors";

/** The longest a sign-in stays open (the server closes it then, too). */
export const SIGN_IN_LIMIT_MS = 15 * 60 * 1000;
const COLS = 80;
const ROWS = 20;

/** How a sign-in ended: the tool's exit, or the window closing without one. */
export type SignInEnd =
  | { kind: "exit"; code: number; timedOut: boolean }
  | { kind: "closed" }
  | { kind: "time-limit" };

/** A design token's current value, for the terminal's colours. */
function token(name: string): string | undefined {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || undefined;
}

/** The text on the terminal's screen, with lines the terminal wrapped
 * joined again, so a long link reads as one. */
function screenOf(term: Terminal): string {
  const buffer = term.buffer.active;
  let text = "";
  let previousLength = 0;
  for (let y = 0; y < buffer.length; y++) {
    const line = buffer.getLine(y);
    if (!line) continue;
    const content = line.translateToString(true);
    // A line the terminal wrapped, or one the tool filled to the edge itself.
    const continues = y > 0 && (line.isWrapped || previousLength >= COLS);
    text += (continues ? "" : "\n") + content;
    previousLength = content.length;
  }
  return text;
}

function hostOf(link: string): string {
  try {
    return new URL(link).host;
  } catch {
    return link;
  }
}

const HINT_KEY = {
  claude: "hintClaude",
  codex: "hintCodex",
  agy: "hintAgy",
  grok: "hintGrok",
} as const;

export function SignInTerminal({
  tool,
  label,
  onEnd,
}: {
  tool: AiToolName;
  label: string;
  onEnd: (end: SignInEnd) => void;
}) {
  const t = useMessages(signInMessages);
  const locale = useLocale();
  const copy = useCopy();
  const host = useRef<HTMLDivElement>(null);
  const [connected, setConnected] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [links, setLinks] = useState<string[]>([]);
  const [code, setCode] = useState<string | null>(null);
  // The parent's callback may change on every render; the connection must not.
  const onEndRef = useRef(onEnd);
  useEffect(() => {
    onEndRef.current = onEnd;
  }, [onEnd]);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let cancelled = false;
    let ended = false;
    let socket: WebSocket | null = null;
    const term = new Terminal({
      cols: COLS,
      rows: ROWS,
      scrollback: 500,
      cursorBlink: true,
      fontFamily: token("--font-mono"),
      theme: {
        background: token("--surface-muted"),
        foreground: token("--text"),
        cursor: token("--text"),
      },
    });
    term.open(element);

    const end = (how: SignInEnd) => {
      if (ended) return;
      ended = true;
      onEndRef.current(how);
    };
    const scan = () => {
      const text = screenOf(term);
      const nextLinks = findLinks(text);
      const nextCode = findDeviceCode(text);
      setLinks((current) =>
        current.length === nextLinks.length && current.every((l, i) => l === nextLinks[i])
          ? current
          : nextLinks,
      );
      setCode(nextCode);
    };
    const typing = term.onData((data) => {
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "input", data }));
      }
    });
    const limit = window.setTimeout(() => {
      end({ kind: "time-limit" });
      socket?.close();
    }, SIGN_IN_LIMIT_MS);

    api
      .issueWebSocketTicket(aiToolTerminalPath(tool))
      .then(({ ticket }) => {
        if (cancelled) return;
        const ws = new WebSocket(api.aiToolTerminalUrl(tool, ticket));
        ws.binaryType = "arraybuffer";
        socket = ws;
        ws.onopen = () => {
          setConnected(true);
          ws.send(JSON.stringify({ type: "resize", cols: COLS, rows: ROWS }));
          term.focus();
        };
        ws.onmessage = (event: MessageEvent) => {
          if (typeof event.data === "string") {
            let frame: { type?: string; code?: unknown; timed_out?: boolean };
            try {
              frame = JSON.parse(event.data);
            } catch {
              return;
            }
            if (frame.type === "exit") {
              const code = typeof frame.code === "number" ? frame.code : -1;
              end({ kind: "exit", code, timedOut: Boolean(frame.timed_out) });
              ws.close();
            } else if (frame.type === "error") {
              setProblem(aiToolErrorText(frame, locale));
            }
            return;
          }
          const bytes =
            event.data instanceof ArrayBuffer
              ? new Uint8Array(event.data)
              : new Uint8Array(event.data as ArrayBufferLike);
          term.write(bytes, scan);
        };
        ws.onclose = () => {
          setConnected(false);
          if (!cancelled && !ended) setProblem((current) => current ?? t.connectionLost);
        };
      })
      .catch((err: unknown) => {
        if (!cancelled) setProblem(aiToolError(err, locale));
      });

    return () => {
      cancelled = true;
      window.clearTimeout(limit);
      typing.dispose();
      socket?.close();
      term.dispose();
    };
    // One sign-in per mount: the tool decides it; texts may change language
    // without restarting the sign-in.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool]);

  function copyCode(event: MouseEvent<HTMLButtonElement>) {
    if (!code) return;
    void copy(code, {
      copied: t.copied,
      failed: t.copyFailed,
      select: nearbyCode(event.currentTarget),
    });
  }

  return (
    <div className="aitools-signin stack stack--3">
      <p className="t-strong">{t.title(label)}</p>
      <p className="t-sm t-muted">{t[HINT_KEY[tool]]}</p>
      {links.length > 0 ? (
        <div className="row row--wrap">
          {links.map((link) => (
            <a
              key={link}
              className="btn btn--primary"
              href={link}
              target="_blank"
              rel="noopener noreferrer"
            >
              <LinkIcon className="icon" />
              {links.length === 1 ? t.openLink : t.openLinkTo(hostOf(link))}
            </a>
          ))}
        </div>
      ) : null}
      {code ? (
        <div className="stack stack--2" role="status">
          <span className="field__label">{t.codeLabel}</span>
          <div className="snippet">
            <code className="aitools-code" data-testid="device-code">
              {code}
            </code>
            <Button size="sm" onClick={copyCode}>
              <CopyIcon className="icon--sm" />
              {t.copy}
            </Button>
          </div>
          <p className="t-sm t-muted">{t.codeHint}</p>
        </div>
      ) : null}
      {problem ? (
        <Callout tone="error" title={problem} role="alert" />
      ) : connected ? (
        <p className="t-sm t-muted">{t.typeHere}</p>
      ) : (
        <p className="t-sm t-muted" role="status">
          {t.starting}
        </p>
      )}
      <div
        className="aitools-terminal"
        ref={host}
        role="group"
        aria-label={t.terminal(label)}
        data-testid="sign-in-terminal"
      />
      <div>
        <Button onClick={() => onEnd({ kind: "closed" })}>{problem ? t.close : t.cancel}</Button>
      </div>
    </div>
  );
}
