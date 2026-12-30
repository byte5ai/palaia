#!/usr/bin/env node
/**
 * palaia-proxy — the thin stdio↔hub bridge packaged inside the MCPB bundle
 * (SPEC-306 deliverable #1).
 *
 * Claude Desktop launches this script as a plain stdio MCP server (it
 * ships a Node runtime, so no dependency install is needed — this file is
 * self-contained: only Node's own builtins are imported, nothing from
 * `node_modules`). Every JSON-RPC message palaia-proxy reads from stdin is
 * forwarded, unmodified, as one MCP *streamable HTTP* request to the real
 * hub named by its config; every response the hub sends back is written,
 * unmodified, to stdout. Claude Desktop / Claude Code never know they are
 * not talking to the hub directly.
 *
 * Configuration arrives as environment variables — the values Claude
 * Desktop's `user_config`-driven settings UI resolves from
 * `manifest.json` (see `../manifest.template.json`) into
 * `mcp_config.env`, or the values `/api/connect/mcpb` bakes into a
 * personalized manifest before signing and streaming it (see
 * `palaia_hub.mcpb.builder`):
 *
 *   PALAIA_HUB_URL      required. The tool set's MCP endpoint, e.g.
 *                        "https://hub.example.com/mcp/default".
 *   PALAIA_TOKEN         a bearer token (SPEC-108). Mutually exclusive
 *                        with PALAIA_OAUTH — token mode wins if both are
 *                        somehow set, since an explicit secret is a
 *                        stronger signal than a flag.
 *   PALAIA_OAUTH         "1" to use OAuth 2.1 + PKCE (SPEC-203) instead of
 *                        a static token. Requires PALAIA_ISSUER.
 *   PALAIA_ISSUER        the authorization server's issuer origin, e.g.
 *                        "https://hub.example.com". OAuth mode only.
 *   PALAIA_PROFILE       the tool set's path (a `gateway.profiles` entry in
 *                        config.yaml); used as the OAuth `resource`
 *                        indicator and to key the on-disk credential
 *                        cache. Defaults to "default".
 *   PALAIA_CREDENTIALS_FILE
 *                        override the on-disk path OAuth tokens are
 *                        cached at. Defaults under the OS config dir —
 *                        see `defaultCredentialsPath()`.
 *   PALAIA_LOG_LEVEL     "debug" for verbose stderr diagnostics. Default:
 *                        only warnings/errors are printed.
 *
 * Nothing here ever writes to stdout except a forwarded JSON-RPC message —
 * stdout *is* the MCP transport, so a stray `console.log` would corrupt
 * the stream from the client's point of view. Every diagnostic goes to
 * stderr (`log()` below), which is exactly what the acceptance criterion
 * ("clear stderr diagnostics", "no stack trace vomit") asks for.
 */

import { createServer as createHttpServer } from "node:http";
import http from "node:http";
import https from "node:https";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { execFile } from "node:child_process";
import { StringDecoder } from "node:string_decoder";
import { fileURLToPath } from "node:url";

// --------------------------------------------------------------------------
// Small helpers
// --------------------------------------------------------------------------

const LOG_LEVEL = (process.env.PALAIA_LOG_LEVEL || "info").toLowerCase();

/** Every diagnostic goes to stderr — stdout is the MCP wire, never a log. */
export function log(level, message) {
  if (level === "debug" && LOG_LEVEL !== "debug") return;
  process.stderr.write(`palaia-proxy: ${message}\n`);
}

/** Exponential backoff with a cap, deterministic (no jitter) so it is
 * trivial to assert on in a test. Attempt 0 -> baseMs, capped at maxMs. */
export function backoffDelayMs(attempt, { baseMs = 250, maxMs = 5000 } = {}) {
  return Math.min(maxMs, baseMs * 2 ** attempt);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Where OAuth tokens are cached, keyed by hub URL so two tool sets on the
 * same machine never collide. Kept out of the bundle's own install
 * directory (which Claude Desktop can wipe/replace on update) — under the
 * user's own config-style directory instead. */
export function defaultCredentialsPath(hubUrl) {
  const key = crypto.createHash("sha256").update(hubUrl).digest("hex").slice(0, 16);
  const base =
    process.env.XDG_CONFIG_HOME ||
    (process.platform === "darwin"
      ? path.join(os.homedir(), "Library", "Application Support")
      : process.platform === "win32"
        ? process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming")
        : path.join(os.homedir(), ".config"));
  return path.join(base, "palaia", "mcpb-credentials", `${key}.json`);
}

// --------------------------------------------------------------------------
// PKCE (RFC 7636) — pure functions, unit-testable with no network at all.
// --------------------------------------------------------------------------

export function base64url(buffer) {
  return buffer
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/g, "");
}

export function newCodeVerifier() {
  return base64url(crypto.randomBytes(32));
}

export function codeChallengeFor(verifier) {
  return base64url(crypto.createHash("sha256").update(verifier).digest());
}

// --------------------------------------------------------------------------
// A minimal streamable-HTTP client — POST JSON-RPC, read back either a
// single `application/json` body or a `text/event-stream` of one or more
// JSON-RPC messages (mcp/server/streamable_http.py's own two response
// shapes — see that module for the exact header names this mirrors).
// --------------------------------------------------------------------------

export class HttpError extends Error {
  constructor(status, body) {
    super(`hub answered ${status}`);
    this.status = status;
    this.body = body;
  }
}

/** The sign-in did not come to an end. The request that needed it gets this
 * message and is not repeated by itself: that would open the next window. */
export class SignInError extends Error {
  constructor(message) {
    super(message);
    this.name = "SignInError";
  }
}

/** The connection broke after a request that may have changed something
 * had reached the hub (issue #1094): it may or may not have run, so it is
 * not sent again — a lost answer to a Telegram send must not send the
 * message twice. */
export class OutcomeUnknownError extends Error {
  constructor(message, cause) {
    const tool = message?.params?.name ? ` (${message.params.name})` : "";
    super(
      `the connection to the hub broke after the request${tool} reached it, so it is ` +
        "unknown whether it ran. It was not sent again, so it cannot happen twice. " +
        "Check whether it took effect (for a message: look in the chat) before trying again.",
    );
    this.name = "OutcomeUnknownError";
    this.cause = cause;
  }
}

/** Whether `message` may be sent again after it reached the hub and the
 * answer was lost: everything but a tool call, which may write. */
export function safeToRepeat(message) {
  return !(message && message.method === "tools/call");
}

function isSuccess(statusCode) {
  return Boolean(statusCode) && statusCode >= 200 && statusCode < 300;
}

/** One streamable-HTTP session against one hub endpoint. */
export class HubConnection {
  constructor(url, { getAuthHeader, onMessage }) {
    this.url = new URL(url);
    this.getAuthHeader = getAuthHeader;
    this.onMessage = onMessage;
    this.sessionId = null;
    this._transport = this.url.protocol === "https:" ? https : http;
    // The most recent `initialize` message this connection sent — cached
    // so a restarted hub (which has forgotten every session id, and 404s
    // the next request over the old one) can be transparently
    // re-initialized without the upstream MCP client (which still
    // believes its original handshake holds) ever finding out. See the
    // 404 branch in `send()` below.
    this._lastInitialize = null;
  }

  /** POST one JSON-RPC message; resolves once the hub's reply (if any) has
   * been delivered to `onMessage`. Retries connection-level failures with
   * backoff. A 404 on a session id the hub no longer recognizes (a
   * restart) triggers one transparent re-initialize + retry; any other
   * HTTP-level error (401, 5xx, …) is not retried here — the caller
   * decides (e.g. a 401 triggers a token refresh + one retry in OAuth
   * mode; see `run()` below). */
  async send(message, { maxAttempts = 5 } = {}) {
    if (message && message.method === "initialize") {
      this._lastInitialize = message;
    }
    try {
      return await this._sendWithRetry(message, maxAttempts);
    } catch (err) {
      const sessionWasStale =
        err instanceof HttpError &&
        err.status === 404 &&
        this.sessionId !== null &&
        this._lastInitialize !== null &&
        message.method !== "initialize";
      if (!sessionWasStale) throw err;
      log("info", "the hub no longer recognizes this session (it likely restarted); reconnecting.");
      this.sessionId = null;
      // Replay the original handshake so the new hub process has a
      // session at all, but never deliver *this* reply — the real client
      // already consumed the reply to its own, earlier `initialize` call
      // and has no idea this one exists.
      await this._sendWithRetry(this._lastInitialize, maxAttempts, { deliver: false });
      return await this._sendWithRetry(message, maxAttempts);
    }
  }

  async _sendWithRetry(message, maxAttempts, { deliver = true } = {}) {
    let lastError;
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      try {
        return await this._sendOnce(message, { deliver });
      } catch (err) {
        // Not a connection failure.
        if (err instanceof HttpError || err instanceof SignInError) throw err;
        // A request that reached the hub is repeated only when repeating
        // it cannot do anything twice.
        if (err.reachedHub && !safeToRepeat(message)) throw new OutcomeUnknownError(message, err);
        lastError = err;
        const delay = backoffDelayMs(attempt);
        log(
          "debug",
          `connection attempt ${attempt + 1}/${maxAttempts} to ${this.url.origin} failed ` +
            `(${err.code || err.message}); retrying in ${delay}ms`,
        );
        await sleep(delay);
      }
    }
    throw lastError;
  }

  /** One POST. A connection-level failure is thrown with `reachedHub`
   * set once the connection to the hub was up — from then on the hub may
   * have read and acted on the request. A request that is not safe to
   * repeat always goes over a fresh connection, so "the connection never
   * came up" is a reliable sign that the hub never saw it (a reused
   * keep-alive connection the hub had just closed is not). */
  async _sendOnce(message, options = {}) {
    const state = { reached: false };
    try {
      return await this._post(message, options, state);
    } catch (err) {
      if (!(err instanceof HttpError) && err && typeof err === "object") {
        err.reachedHub = state.reached;
      }
      throw err;
    }
  }

  async _post(message, { deliver = true } = {}, state = { reached: false }) {
    const body = Buffer.from(JSON.stringify(message), "utf8");
    const headers = {
      "content-type": "application/json",
      accept: "application/json, text/event-stream",
      "content-length": String(body.length),
    };
    const auth = await this.getAuthHeader();
    if (auth) headers.authorization = auth;
    if (this.sessionId) headers["mcp-session-id"] = this.sessionId;

    const fresh = !safeToRepeat(message);
    const connected = this.url.protocol === "https:" ? "secureConnect" : "connect";
    const response = await new Promise((resolve, reject) => {
      const req = this._transport.request(
        this.url,
        { method: "POST", headers, ...(fresh ? { agent: false } : {}) },
        (res) => resolve(res),
      );
      req.on("socket", (socket) => {
        if (!socket.connecting) state.reached = true;
        else socket.once(connected, () => (state.reached = true));
      });
      req.on("error", reject);
      req.write(body);
      req.end();
    });

    const sid = response.headers["mcp-session-id"];
    if (sid) this.sessionId = sid;

    // Anything but a 2xx is an error, a redirect included: the proxy
    // follows none (the hub answers its MCP address directly), and a 3xx
    // treated as an empty success left the client waiting forever for a
    // reply that never came (issue #705).
    if (!isSuccess(response.statusCode)) {
      const chunks = [];
      for await (const chunk of response) chunks.push(chunk);
      const error = new HttpError(response.statusCode, Buffer.concat(chunks).toString("utf8"));
      error.authorization = auth;
      throw error;
    }

    // 202 Accepted with no body: the hub is acknowledging a notification
    // or a JSON-RPC *response* we sent it (e.g. the client's own reply to
    // a server-initiated request) — nothing to forward.
    if (response.statusCode === 202) {
      response.resume();
      return;
    }

    const contentType = String(response.headers["content-type"] || "");
    const deliverTo = deliver ? this.onMessage : () => {};
    if (contentType.startsWith("text/event-stream")) {
      await this._consumeSse(response, deliverTo);
    } else {
      const chunks = [];
      for await (const chunk of response) chunks.push(chunk);
      const text = Buffer.concat(chunks).toString("utf8").trim();
      if (text) deliverTo(JSON.parse(text));
    }
  }

  /** Parse an SSE body into individual `data:` frames, forwarding each
   * parsed JSON-RPC message as it arrives (not batched to the end) — a
   * `tools/call` that streams progress notifications ahead of its final
   * response must not make the client wait for the whole thing. */
  async _consumeSse(response, deliverTo = this.onMessage) {
    let buffer = "";
    // A character's UTF-8 bytes can arrive split over two chunks; the
    // decoder holds the first part back until the rest is there (#1094).
    const decoder = new StringDecoder("utf8");
    for await (const chunk of response) {
      // The SSE line terminator is CRLF, CR, or LF (the spec allows all
      // three; sse-starlette — what mcp's Python SDK uses server-side —
      // emits CRLF). Normalizing the whole accumulated buffer (not just
      // the newest chunk) on every append means a CRLF split across two
      // chunk boundaries still ends up correct once the second chunk
      // arrives, rather than leaving a stray bare `\r` behind.
      buffer = (buffer + decoder.write(chunk)).replace(/\r\n/g, "\n");
      let sep;
      // SSE frames are separated by a blank line.
      while ((sep = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, sep);
        buffer = buffer.slice(sep + 2);
        for (const line of frame.split("\n")) {
          if (!line.startsWith("data:")) continue;
          const data = line.slice(5).trim();
          if (!data) continue;
          deliverTo(JSON.parse(data));
        }
      }
    }
  }

  /** Best-effort standalone GET SSE stream for server-initiated pushes
   * (streamable-http's other half — a server may send a request or
   * notification with no matching client POST in flight). Not every
   * server implements this; a non-2xx here is logged once and otherwise
   * ignored; palaia's own memory tools do not push anything unsolicited
   * today, so this is forward-looking, not load-bearing. */
  async openPushStream() {
    for (let attempt = 0; ; attempt++) {
      try {
        await this._pushStreamOnce();
        attempt = 0; // a clean read to completion resets backoff
      } catch (err) {
        log("debug", `push stream ended (${err.message}); reconnecting`);
      }
      await sleep(backoffDelayMs(Math.min(attempt, 6)));
    }
  }

  async _pushStreamOnce() {
    const headers = { accept: "text/event-stream" };
    // Nobody asked for this stream, so it never opens a sign-in window.
    const auth = await this.getAuthHeader({ mayAsk: false });
    if (auth) headers.authorization = auth;
    if (this.sessionId) headers["mcp-session-id"] = this.sessionId;

    const response = await new Promise((resolve, reject) => {
      const req = this._transport.request(this.url, { method: "GET", headers }, resolve);
      req.on("error", reject);
      req.end();
    });
    if (!isSuccess(response.statusCode)) {
      response.resume();
      throw new Error(`push stream not available (status ${response.statusCode})`);
    }
    await this._consumeSse(response);
    throw new Error("push stream closed by hub");
  }
}

// --------------------------------------------------------------------------
// OAuth 2.1 + PKCE + DCR — the client half of SPEC-203, run once (or once
// per expired refresh token) rather than per request.
// --------------------------------------------------------------------------

function httpJson(method, url, { body, headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const target = new URL(url);
    const transport = target.protocol === "https:" ? https : http;
    const payload = body ? Buffer.from(body, "utf8") : null;
    const req = transport.request(
      target,
      { method, headers: payload ? { ...headers, "content-length": String(payload.length) } : headers },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const text = Buffer.concat(chunks).toString("utf8");
          resolve({ status: res.statusCode, headers: res.headers, text });
        });
      },
    );
    req.on("error", reject);
    if (payload) req.write(payload);
    req.end();
  });
}

/** Fetches RFC 8414 authorization-server metadata. */
async function discoverAuthServer(issuer) {
  const res = await httpJson("GET", `${issuer.replace(/\/$/, "")}/.well-known/oauth-authorization-server`);
  if (res.status !== 200) {
    throw new Error(`could not read authorization-server metadata (status ${res.status})`);
  }
  return JSON.parse(res.text);
}

/** RFC 7591 dynamic client registration with a loopback redirect URI on
 * the given port — the exact shape `palaia_hub.oauth.clients.register_dcr_client`
 * accepts, and the redirect URI Claude Code's own escape hatch
 * (`--callback-port`) uses, documented in
 * `v3/docs/client-matrix-results.md` §2.3. */
async function registerClient(metadata, redirectUri) {
  const res = await httpJson("POST", metadata.registration_endpoint, {
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ client_name: "palaia-proxy", redirect_uris: [redirectUri] }),
  });
  if (res.status !== 201) {
    throw new SignInError(`palaia did not accept the sign-in (status ${res.status}).`);
  }
  return JSON.parse(res.text).client_id;
}

/** How long a sign-in window may stay unanswered. A closed window tells
 * nobody, so without a limit the requests behind it waited forever. */
export const SIGN_IN_TIMEOUT_MS = 5 * 60_000;

/** Opens a one-shot loopback HTTP server on an ephemeral port to catch the
 * authorize redirect, exactly the pattern RFC 8252 §7.3 describes (and
 * that #233, fixed server-side, made work on the default path). Exposes
 * the assigned port before the callback lands (the authorize URL needs
 * that port in its `redirect_uri` before the browser is opened), and
 * resolves `code` once the redirect lands on `/callback` carrying
 * `expectedState`. Any other request — another path, or a `state` that is
 * not this sign-in's — is answered and ignored, and the server keeps
 * waiting for the real one (issue #1094): a stray local request must not
 * end the sign-in. After `timeoutMs` without it, `code` fails. `stop` ends
 * the wait early. */
export function startCallbackServer(expectedState, { timeoutMs = SIGN_IN_TIMEOUT_MS } = {}) {
  let resolveCode;
  let rejectCode;
  const codePromise = new Promise((resolve, reject) => {
    resolveCode = resolve;
    rejectCode = reject;
  });
  codePromise.catch(() => {}); // whoever awaits it handles it
  let timer;
  const stop = () => {
    clearTimeout(timer);
    server.close();
  };
  const server = createHttpServer((req, res) => {
    const url = new URL(req.url, "http://127.0.0.1");
    if (req.method !== "GET" || url.pathname !== "/callback") {
      res.writeHead(404, { "content-type": "text/plain" });
      res.end("not found");
      return;
    }
    if (!expectedState || url.searchParams.get("state") !== expectedState) {
      res.writeHead(400, { "content-type": "text/plain" });
      res.end("this sign-in link is not the one palaia is waiting for");
      return;
    }
    res.writeHead(200, { "content-type": "text/html" });
    res.end("<p>palaia: you can close this window and return to your MCP client.</p>");
    const code = url.searchParams.get("code");
    const error = url.searchParams.get("error");
    stop();
    if (error) rejectCode(new SignInError(`the sign-in was not granted (${error}).`));
    else if (code) resolveCode(code);
    else rejectCode(new SignInError("the sign-in page sent no authorization code."));
  });
  const listening = new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => resolve(server.address().port));
  });
  timer = setTimeout(() => {
    stop();
    const minutes = Math.max(1, Math.round(timeoutMs / 60_000));
    rejectCode(
      new SignInError(
        `nobody signed in to palaia within ${minutes} minute${minutes === 1 ? "" : "s"}, so the ` +
          "request was stopped. Try again, and sign in in the browser window that opens.",
      ),
    );
  }, timeoutMs);
  return { port: listening, code: codePromise, stop };
}

/** The program and arguments that open `url` in the default browser. Never
 * through a shell: the address comes from the sign-in server's discovery
 * document, and a shell would read its `&` (and anything a hostile server
 * put there) as syntax. On Windows that rules out `cmd /c start`; the URL
 * protocol handler opens it instead, as Go's pkg/browser does. Only an
 * http(s) address is opened. */
export function browserCommand(url, platform = process.platform) {
  const parsed = new URL(url);
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    throw new Error(`refusing to open a ${parsed.protocol} address`);
  }
  const href = parsed.href;
  if (platform === "darwin") return ["open", [href]];
  if (platform === "win32") return ["rundll32.exe", ["url.dll,FileProtocolHandler", href]];
  return ["xdg-open", [href]];
}

function openBrowser(url) {
  let command;
  try {
    command = browserCommand(url);
  } catch (err) {
    log("info", `not opening a browser: ${err.message}`);
    return;
  }
  execFile(command[0], command[1], { shell: false, windowsHide: true }, () => {
    // Best-effort only. A headless install (no display) fails here silently;
    // the authorize URL printed to stderr is the real fallback.
  });
}

/** Runs the full OAuth 2.1 + PKCE + DCR code flow once, returns fresh
 * tokens. Prints the authorize URL to stderr unconditionally — a headless
 * environment (no browser, no display) still has a way forward: copy the
 * URL into any browser by hand. */
async function loginWithOAuth({ issuer, profile, openUrl = openBrowser, signInTimeoutMs }) {
  const metadata = await discoverAuthServer(issuer);
  const state = base64url(crypto.randomBytes(16));
  const callback = startCallbackServer(state, { timeoutMs: signInTimeoutMs });
  const verifier = newCodeVerifier();
  let redirectUri;
  let clientId;
  let authorizationCode;
  try {
    redirectUri = `http://127.0.0.1:${await callback.port}/callback`;
    clientId = await registerClient(metadata, redirectUri);

    const authorizeUrl = new URL(metadata.authorization_endpoint);
    authorizeUrl.searchParams.set("response_type", "code");
    authorizeUrl.searchParams.set("client_id", clientId);
    authorizeUrl.searchParams.set("redirect_uri", redirectUri);
    authorizeUrl.searchParams.set("code_challenge", codeChallengeFor(verifier));
    authorizeUrl.searchParams.set("code_challenge_method", "S256");
    authorizeUrl.searchParams.set("state", state);
    authorizeUrl.searchParams.set("resource", `${issuer.replace(/\/$/, "")}/mcp/${profile}/`);

    log("info", "sign-in required. Opening your browser — if nothing opens, visit:");
    log("info", authorizeUrl.toString());
    openUrl(authorizeUrl.toString());

    authorizationCode = await callback.code;
  } finally {
    callback.stop();
  }
  const tokenRes = await httpJson("POST", metadata.token_endpoint, {
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code: authorizationCode,
      client_id: clientId,
      redirect_uri: redirectUri,
      code_verifier: verifier,
    }).toString(),
  });
  if (tokenRes.status !== 200) {
    throw new SignInError(`the sign-in could not be completed (status ${tokenRes.status}).`);
  }
  const tokens = JSON.parse(tokenRes.text);
  return { ...tokens, client_id: clientId, obtained_at: Date.now() };
}

async function refreshOAuthToken({ issuer, refreshToken, clientId }) {
  const metadata = await discoverAuthServer(issuer);
  const res = await httpJson("POST", metadata.token_endpoint, {
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "refresh_token",
      refresh_token: refreshToken,
      client_id: clientId,
    }).toString(),
  });
  if (res.status !== 200) return null;
  const tokens = JSON.parse(res.text);
  return { ...tokens, client_id: clientId, obtained_at: Date.now() };
}

function loadCredentials(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

function saveCredentials(file, credentials) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(credentials, null, 2), { mode: 0o600 });
}

/** Builds the `getAuthHeader()` closure `HubConnection` calls before every
 * request — token mode returns a constant header; OAuth mode logs in (or
 * refreshes) lazily, on the first call, and again whenever the cached
 * access token is expired. `rejected` is a header the hub just answered
 * with 401: its token is renewed even if its time is not up. With
 * `mayAsk: false` no sign-in window opens; the call fails instead.
 *
 * Requests that need a new token at the same time share one refresh and one
 * sign-in (issue #1393). */
export function buildAuthProvider({
  token,
  oauth,
  issuer,
  profile,
  credentialsFile,
  openUrl,
  signInTimeoutMs,
}) {
  if (token) {
    const header = `Bearer ${token}`;
    return async () => header;
  }
  if (!oauth) return async () => null;

  let cached = loadCredentials(credentialsFile);
  let refreshing = null;
  let signingIn = null;

  const headerOf = (creds) => `Bearer ${creds.access_token}`;

  function keep(credentials) {
    cached = credentials;
    saveCredentials(credentialsFile, cached);
    return cached;
  }

  async function refresh() {
    if (!cached || !cached.refresh_token) return null;
    const refreshed = await refreshOAuthToken({
      issuer,
      refreshToken: cached.refresh_token,
      clientId: cached.client_id,
    });
    if (refreshed) {
      return keep({ ...refreshed, refresh_token: refreshed.refresh_token || cached.refresh_token });
    }
    log("info", "cached refresh token no longer works — signing in again.");
    return null;
  }

  async function ensureFresh({ rejected = null, mayAsk = true } = {}) {
    const expiresAt = cached ? cached.obtained_at + cached.expires_in * 1000 : 0;
    if (cached && expiresAt - Date.now() > 30_000 && headerOf(cached) !== rejected) return cached;
    if (!signingIn) {
      refreshing ??= refresh().finally(() => (refreshing = null));
      const refreshed = await refreshing;
      if (refreshed) return refreshed;
      if (!mayAsk) throw new SignInError("not signed in to palaia.");
    }
    signingIn ??= loginWithOAuth({ issuer, profile, openUrl, signInTimeoutMs })
      .then(keep)
      .finally(() => (signingIn = null));
    return signingIn;
  }

  return async (options) => headerOf(await ensureFresh(options));
}

// --------------------------------------------------------------------------
// The stdio<->hub relay loop.
// --------------------------------------------------------------------------

export function readConfigFromEnv(env = process.env) {
  const hubUrl = env.PALAIA_HUB_URL;
  if (!hubUrl) {
    throw new Error(
      "PALAIA_HUB_URL is not set. Fix: reinstall the bundle from your hub's connect page, " +
        "or set it by hand in Claude Desktop's extension settings.",
    );
  }
  const oauth = env.PALAIA_OAUTH === "1" || env.PALAIA_OAUTH === "true";
  const token = env.PALAIA_TOKEN || null;
  if (oauth && !token && !env.PALAIA_ISSUER) {
    throw new Error("PALAIA_OAUTH is set but PALAIA_ISSUER is not. Fix: reinstall the bundle.");
  }
  return {
    hubUrl,
    token,
    oauth: oauth && !token,
    issuer: env.PALAIA_ISSUER || null,
    profile: env.PALAIA_PROFILE || "default",
    credentialsFile: env.PALAIA_CREDENTIALS_FILE || defaultCredentialsPath(hubUrl),
  };
}

export async function run(config, { stdin = process.stdin, stdout = process.stdout } = {}) {
  const getAuthHeader = buildAuthProvider(config);

  const connection = new HubConnection(config.hubUrl, {
    getAuthHeader,
    onMessage: (message) => {
      stdout.write(`${JSON.stringify(message)}\n`);
    },
  });

  const rl = readline.createInterface({ input: stdin, terminal: false });
  let pushStreamStarted = false;

  rl.on("line", (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let message;
    try {
      message = JSON.parse(trimmed);
    } catch {
      log("info", "dropped a line from the client that was not valid JSON.");
      return;
    }
    handle(message).catch((err) => {
      log("info", describeError(err));
      if (message && message.id !== undefined) {
        stdout.write(
          `${JSON.stringify({
            jsonrpc: "2.0",
            id: message.id,
            error: { code: -32000, message: describeError(err) },
          })}\n`,
        );
      }
    });
  });

  async function handle(message) {
    try {
      await connection.send(message);
    } catch (err) {
      if (!(err instanceof HttpError && err.status === 401 && config.oauth)) throw err;
      // Refused before it ran, so it is safe to send once more, with a
      // token that is really a new one.
      log("info", "the hub rejected the current sign-in; renewing it.");
      await getAuthHeader({ rejected: err.authorization });
      await connection.send(message);
    }
    if (!pushStreamStarted && connection.sessionId) {
      pushStreamStarted = true;
      connection.openPushStream().catch(() => {
        // openPushStream never rejects (it loops internally) — this catch
        // exists only so a future change to that contract cannot produce
        // an unhandled rejection.
      });
    }
  }

  await new Promise((resolve) => rl.on("close", resolve));
}

export function describeError(err) {
  if (err instanceof OutcomeUnknownError || err instanceof SignInError) return err.message;
  if (err instanceof HttpError) {
    if (err.status === 401) {
      return "the hub rejected this token or session (401 Unauthorized). Check the credentials in " +
        "your extension settings, or reinstall the bundle from the connect page.";
    }
    if (err.status >= 300 && err.status < 400) {
      return `the hub answered ${err.status} and redirected to another address. Set the ` +
        "extension's hub address to the one palaia's connect page shows.";
    }
    return `the hub answered ${err.status}.`;
  }
  if (err && (err.code === "ECONNREFUSED" || err.code === "ENOTFOUND" || err.code === "ETIMEDOUT")) {
    return `could not reach the hub at the configured address (${err.code}). ` +
      "Check that it is running and reachable, then try again.";
  }
  return `unexpected error: ${err && err.message ? err.message : err}`;
}

// --------------------------------------------------------------------------
// Entry point — not run when this file is imported by a test.
// --------------------------------------------------------------------------

const isMain = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (isMain) {
  try {
    const config = readConfigFromEnv();
    log("info", `forwarding stdio to ${config.hubUrl} (${config.oauth ? "oauth" : "token"} mode)`);
    run(config).catch((err) => {
      log("info", describeError(err));
      process.exit(1);
    });
  } catch (err) {
    log("info", err.message);
    process.exit(1);
  }
}
