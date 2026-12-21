/**
 * Settings › AI tools (SPEC-701) against a fake hub: every row state, the
 * streamed install, and the sign-in terminal from ticket to exit. The
 * terminal library and the WebSocket are stand-ins: jsdom can render
 * neither, and the test needs to see what the page writes and sends.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type { AiToolRow, AiToolsView } from "../../lib/api/client";
import { BrowserLocaleProvider } from "../../lib/LocaleProvider";
import { pageTitlesMessages } from "../../shell/PageTitles.messages";
import { AiTools } from "./AiTools";
import { aiToolsMessages } from "./AiTools.messages";

const xterm = vi.hoisted(() => {
  /** Records what the page writes and lets a test type; its "screen" is
   * the written text without colour codes, one buffer line per line. */
  class FakeTerminal {
    static instances: FakeTerminal[] = [];
    readonly options: unknown;
    writes: Uint8Array[] = [];
    text = "";
    opened = false;
    disposed = false;
    private listeners: ((data: string) => void)[] = [];

    constructor(options: unknown) {
      this.options = options;
      FakeTerminal.instances.push(this);
    }
    open() {
      this.opened = true;
    }
    write(data: Uint8Array | string, done?: () => void) {
      if (typeof data !== "string") this.writes.push(data);
      this.text += typeof data === "string" ? data : new TextDecoder().decode(data);
      done?.();
    }
    onData(listener: (data: string) => void) {
      this.listeners.push(listener);
      return { dispose: () => (this.listeners = this.listeners.filter((l) => l !== listener)) };
    }
    /** The person types. */
    type(data: string) {
      for (const listener of this.listeners) listener(data);
    }
    focus() {}
    dispose() {
      this.disposed = true;
    }
    get buffer() {
      // eslint-disable-next-line no-control-regex
      const lines = this.text.replace(/\u001b\[[0-9;]*m/g, "").replace(/\r\n/g, "\n").split("\n");
      return {
        active: {
          length: lines.length,
          getLine: (y: number) => ({ isWrapped: false, translateToString: () => lines[y] ?? "" }),
        },
      };
    }
  }
  return { FakeTerminal };
});

vi.mock("@xterm/xterm", () => ({ Terminal: xterm.FakeTerminal }));

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  readonly url: string;
  readyState = FakeWebSocket.CONNECTING;
  binaryType = "blob";
  sent: string[] = [];
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: unknown) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    if (this.readyState === FakeWebSocket.CLOSED) return;
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({});
  }
  /** The hub accepted the connection. */
  accept() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }
  /** Bytes from the sign-in command, as the hub sends them: binary. */
  output(text: string) {
    this.onmessage?.({ data: new TextEncoder().encode(text).buffer });
  }
  frame(body: unknown) {
    this.onmessage?.({ data: JSON.stringify(body) });
  }
}

function row(tool: AiToolRow["tool"], label: string, overrides: Partial<AiToolRow> = {}): AiToolRow {
  return {
    tool,
    label,
    state: "not_installed",
    found: false,
    path: null,
    version: null,
    signed_in: null,
    plan: null,
    confinement: "pending",
    confinement_reason: null,
    can_sign_out: true,
    sign_in_hint: null,
    ram_warning: false,
    route_error: null,
    route_enforced: null,
    route_enforcement_reason: null,
    ...overrides,
  };
}

const INSTALLED = { found: true, path: "/home/pi/.local/bin/x", version: "1.2.3" };

function view(tools: AiToolRow[], overrides: Partial<AiToolsView> = {}): AiToolsView {
  return {
    available: true,
    reason: null,
    helper: { version: "1", user: "pi", arch: "aarch64", glibc: "2.36", mem_mb: 2048 },
    tools,
    ...overrides,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
  contentType: string | undefined;
}

/** A hub whose answers a test sets; an install's answer is a stream the
 * test feeds line by line. */
function fakeHub(initial: AiToolsView) {
  const state = {
    view: initial,
    /** `METHOD /path` → the error answer the hub gives there. */
    refusals: new Map<string, { status: number; body: unknown }>(),
  };
  const calls: Call[] = [];
  let feed: ReadableStreamDefaultController<Uint8Array> | null = null;
  const json = (body: unknown, status = 200) =>
    Promise.resolve(
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
    );
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://palaia.local:8420");
    const method = (init?.method ?? "GET").toUpperCase();
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    const contentType = new Headers(init?.headers).get("content-type") ?? undefined;
    calls.push({ method, path: url.pathname, body, contentType });
    const refusal = state.refusals.get(`${method} ${url.pathname}`);
    if (refusal) return json(refusal.body, refusal.status);
    if (method === "GET" && url.pathname === "/api/ai-tools") return json(state.view);
    if (method === "POST" && url.pathname === "/api/ai-tools/refresh") return json(state.view);
    const install = /^\/api\/ai-tools\/(\w+)\/install$/.exec(url.pathname);
    if (method === "POST" && install) {
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          feed = controller;
        },
      });
      return Promise.resolve(
        new Response(body, { status: 200, headers: { "content-type": "application/x-ndjson" } }),
      );
    }
    if (method === "POST" && url.pathname === "/api/ws-tickets") {
      return json({ ticket: "tkt-7f3a", expires_in: 30 });
    }
    if (method === "POST" && /\/sign-out$/.test(url.pathname)) return json({ ok: true, code: 0 });
    return json({ detail: "not in this fake" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    state,
    calls,
    /** Send install lines; `exit` ends the stream after the line. */
    line(body: unknown) {
      feed!.enqueue(new TextEncoder().encode(`${JSON.stringify(body)}\n`));
    },
    end() {
      feed!.close();
    },
    count(method: string, path: string) {
      return calls.filter((c) => c.method === method && c.path === path).length;
    },
    contentTypes(method: string, path: string) {
      return calls.filter((c) => c.method === method && c.path === path).map((c) => c.contentType);
    },
    bodies(method: string, path: string) {
      return calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
    },
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/ai-tools"]}>
      <ToastProvider>
        <AiTools />
      </ToastProvider>
    </MemoryRouter>,
    { wrapper: BrowserLocaleProvider },
  );
}

function rowOf(tool: string) {
  return within(screen.getByTestId(`ai-tool-${tool}`));
}

async function findRow(tool: string) {
  return within(await screen.findByTestId(`ai-tool-${tool}`));
}

describe("Settings › AI tools", () => {
  beforeEach(() => {
    xterm.FakeTerminal.instances = [];
    FakeWebSocket.instances = [];
    vi.stubGlobal("WebSocket", FakeWebSocket);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows the sign-in hint above the sign-in terminal, in the browser's language", async () => {
    Object.defineProperty(navigator, "languages", { value: ["de-DE", "en"], configurable: true });
    try {
      const english = "Open the link, sign in with your Claude account, then paste the code the browser shows.";
      fakeHub(
        view([
          row("claude", "Claude Code", {
            ...INSTALLED,
            signed_in: false,
            state: "signed_out",
            sign_in_hint: english,
          }),
        ]),
      );
      renderPage();
      const claude = await findRow("claude");
      const german = /Öffne den Link, melde dich mit deinem Claude-Konto an/;
      // Not in the row itself: only once the sign-in starts (issue #1240).
      expect(claude.queryByText(german)).toBeNull();
      fireEvent.click(claude.getByRole("button", { name: "Anmelden" }));
      expect(await claude.findByText(german)).toBeInTheDocument();
      expect(claude.queryByText(new RegExp(english.slice(0, 30)))).toBeNull();
    } finally {
      Object.defineProperty(navigator, "languages", { value: ["en-US", "en"], configurable: true });
    }
  });

  it("shows each tool's network route and links to its settings", async () => {
    const signedIn = { ...INSTALLED, signed_in: true, state: "signed_in" as const };
    fakeHub(
      view([
        row("claude", "Claude Code", signedIn),
        row("codex", "Codex", { ...signedIn, route_enforced: true }),
        row("agy", "Antigravity", {
          ...signedIn,
          route_enforced: false,
          route_enforcement_reason: "this kernel has no Landlock",
        }),
        row("grok", "Grok Build", {
          ...INSTALLED,
          route_error: "The route gateway is not running.",
        }),
      ]),
    );
    renderPage();

    await screen.findByTestId("ai-tool-claude");
    // On the direct route there is nothing to say.
    expect(rowOf("claude").queryByRole("link")).toBeNull();
    expect(
      rowOf("codex").getByText(/Goes online only through its network route/),
    ).toBeInTheDocument();
    expect(
      rowOf("agy").getByText(/can't block other ways online: this kernel has no Landlock/),
    ).toBeInTheDocument();
    expect(
      rowOf("grok").getByText(
        /can't be used right now, so palaia doesn't start it: The route gateway is not running\./,
      ),
    ).toBeInTheDocument();
    for (const tool of ["codex", "agy", "grok"]) {
      expect(rowOf(tool).getByRole("link", { name: "Settings › Network route" })).toHaveAttribute(
        "href",
        "/settings/network",
      );
    }
  });

  it("shows the network route in the browser's language", async () => {
    Object.defineProperty(navigator, "languages", { value: ["de-DE", "en"], configurable: true });
    try {
      fakeHub(
        view([
          row("codex", "Codex", {
            ...INSTALLED,
            signed_in: true,
            state: "signed_in",
            route_enforced: false,
            route_enforcement_reason: null,
          }),
        ]),
      );
      renderPage();
      const codex = await findRow("codex");
      expect(
        codex.getByText(/aber palaia kann andere Wege ins Netz nicht sperren\./),
      ).toBeInTheDocument();
      expect(codex.getByRole("link", { name: "Einstellungen › Netzwerkroute" })).toBeInTheDocument();
    } finally {
      Object.defineProperty(navigator, "languages", { value: ["en-US", "en"], configurable: true });
    }
  });

  it("shows each tool's state with the action that moves it on", async () => {
    fakeHub(
      view([
        row("claude", "Claude Code", { ram_warning: true }),
        row("codex", "Codex", { ...INSTALLED, signed_in: false, state: "signed_out" }),
        row("agy", "Antigravity", {
          ...INSTALLED,
          signed_in: true,
          state: "signed_in",
          plan: "Google AI Pro",
          confinement: "passed",
          can_sign_out: false,
        }),
        row("grok", "Grok Build", {
          ...INSTALLED,
          signed_in: true,
          state: "cannot_confine",
          confinement: "failed",
          confinement_reason: "the test session wrote a file",
        }),
      ]),
    );
    renderPage();

    await screen.findByTestId("ai-tool-claude");
    expect(screen.getByText(/palaia never sees or stores your sign-ins/i)).toBeInTheDocument();

    expect(rowOf("claude").getByText("Not installed", { selector: ".pill" })).toBeInTheDocument();
    // The pill carries the state; the row text does not repeat it (issue #1240).
    expect(rowOf("claude").queryByText(/Not on this server/)).not.toBeInTheDocument();
    expect(rowOf("claude").getByRole("button", { name: "Install" })).toBeEnabled();
    expect(
      rowOf("claude").getByText(/asks for at least 4 GB of memory; this server has 2 GB/),
    ).toBeInTheDocument();

    expect(rowOf("codex").getByText("Not signed in", { selector: ".pill" })).toBeInTheDocument();
    expect(rowOf("codex").getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(rowOf("codex").getByText("Version 1.2.3")).toBeInTheDocument();
    expect(rowOf("codex").queryByText(/Sign in with your own account/)).not.toBeInTheDocument();
    expect(rowOf("codex").queryByText(/4 GB/)).not.toBeInTheDocument();

    expect(rowOf("agy").getByText("Signed in", { selector: ".pill" })).toBeInTheDocument();
    expect(rowOf("agy").getByText("Version 1.2.3 · Plan: Google AI Pro")).toBeInTheDocument();
    expect(rowOf("agy").queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();

    expect(screen.getByTestId("ai-tool-grok")).toHaveClass("aitools-row--off");
    expect(rowOf("grok").getByText("Can't be used", { selector: ".pill" })).toBeInTheDocument();
    expect(rowOf("grok").getByText(/the test session wrote a file/)).toBeInTheDocument();
    expect(screen.getByTestId("ai-tool-codex")).not.toHaveClass("aitools-row--off");
  });

  describe("after securing the server moved the tools (issue 826)", () => {
    const moved = () =>
      view(
        [
          row("claude", "Claude Code", { ...INSTALLED, state: "signed_out", signed_in: false }),
          row("grok", "Grok Build"),
        ],
        {
          helper: { version: "1", user: "palaia-tools", arch: "x86_64", glibc: "2.39", mem_mb: 8192 },
          moved: { from_user: "ubuntu", tools: ["claude", "grok"] },
        },
      );

    it("says why the tools need installing or signing in again, naming them", async () => {
      fakeHub(moved());
      renderPage();
      const note = await screen.findByTestId("ai-tools-moved");
      expect(note).toHaveTextContent("Sign in to your AI tools again");
      expect(note).toHaveTextContent(
        "Since this server was secured, palaia runs the AI tools as its own user palaia-tools, no longer as ubuntu. " +
          "Their sign-ins stayed with ubuntu, and palaia doesn't use them. " +
          "Install or sign in again below: Claude Code and Grok Build.",
      );
      expect(rowOf("claude").getByRole("button", { name: "Sign in" })).toBeInTheDocument();
      expect(rowOf("grok").getByRole("button", { name: "Install" })).toBeInTheDocument();
    });

    it("says it in German for a German browser", async () => {
      Object.defineProperty(navigator, "languages", { value: ["de-DE", "en"], configurable: true });
      try {
        fakeHub(moved());
        renderPage();
        expect(await screen.findByTestId("ai-tools-moved")).toHaveTextContent(
          "Installiere sie oder melde dich unten erneut an: Claude Code und Grok Build.",
        );
      } finally {
        Object.defineProperty(navigator, "languages", { value: ["en-US", "en"], configurable: true });
      }
    });

    it("says nothing once nothing is left to do", async () => {
      const hub = fakeHub({ ...moved(), moved: null });
      renderPage();
      await findRow("claude");
      expect(hub.count("GET", "/api/ai-tools")).toBeGreaterThan(0);
      expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
    });
  });

  it("shows an unknown sign-in as unchecked, not as signed out, with no sign-in button", async () => {
    fakeHub(
      view([row("codex", "Codex", { ...INSTALLED, signed_in: null, state: "sign_in_unknown" })]),
    );
    renderPage();

    await screen.findByTestId("ai-tool-codex");
    expect(rowOf("codex").getByText("Sign-in not checked", { selector: ".pill" })).toBeInTheDocument();
    expect(rowOf("codex").queryByText("Not signed in")).not.toBeInTheDocument();
    expect(rowOf("codex").queryByRole("button", { name: "Sign in" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
  });

  it("reads the list again every few seconds while a check runs, then stops", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const checking = row("codex", "Codex", {
      ...INSTALLED,
      signed_in: true,
      state: "checking",
      plan: "Plus",
    });
    const hub = fakeHub(view([checking]));
    renderPage();

    const pill = await (await findRow("codex")).findByText("Checking", { selector: ".pill" });
    // It visibly runs and says how long it may take, so it never looks frozen.
    expect(pill.querySelector(".pill__dot--busy")).not.toBeNull();
    expect(rowOf("codex").getByText("Version 1.2.3")).toBeInTheDocument();
    expect(rowOf("codex").getByText("Takes up to 5 minutes.")).toBeInTheDocument();
    hub.state.view = view([{ ...checking, state: "signed_in", confinement: "passed" }]);
    await act(() => vi.advanceTimersByTimeAsync(4_500));
    expect(await (await findRow("codex")).findByText("Signed in", { selector: ".pill" })).toBeInTheDocument();
    const reads = hub.count("GET", "/api/ai-tools");
    expect(reads).toBe(2);
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(hub.count("GET", "/api/ai-tools")).toBe(reads);
  });

  it("says when a check ended without a result, with Check again on the row, and stops reading", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const stopped = row("agy", "Antigravity", {
      ...INSTALLED,
      signed_in: true,
      state: "check_incomplete",
      confinement_reason: "the restriction check timed out; it is tried again later",
    });
    const hub = fakeHub(view([stopped]));
    renderPage();

    const agy = await findRow("agy");
    const pill = agy.getByText("Check didn't finish", { selector: ".pill" });
    expect(pill.querySelector(".pill__dot--busy")).toBeNull();
    expect(agy.getByText("Stopped after 5 minutes without a result.")).toBeInTheDocument();
    expect(agy.queryByText(/timed out/)).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(hub.count("GET", "/api/ai-tools")).toBe(1);

    hub.state.view = view([{ ...stopped, state: "checking", confinement_reason: null }]);
    fireEvent.click(agy.getByRole("button", { name: "Check again" }));
    expect(await (await findRow("agy")).findByText("Checking", { selector: ".pill" })).toBeInTheDocument();
    expect(hub.count("POST", "/api/ai-tools/refresh")).toBe(1);
  });

  it("passes on the tool's own message when its check stopped, e.g. a region the provider refuses", async () => {
    fakeHub(
      view([
        row("agy", "Antigravity", {
          ...INSTALLED,
          signed_in: true,
          state: "check_incomplete",
          confinement_reason:
            "the restriction check did not finish (FAILED_PRECONDITION (code 400): User location is not supported for the API use.); it is tried again later",
        }),
      ]),
    );
    renderPage();
    expect(
      await (await findRow("agy")).findByText(
        "The tool answered: FAILED_PRECONDITION (code 400): User location is not supported for the API use.",
      ),
    ).toBeInTheDocument();
  });

  it("checks again on request, past the helper's cache", async () => {
    const hub = fakeHub(view([row("codex", "Codex")]));
    renderPage();
    await screen.findByTestId("ai-tool-codex");
    hub.state.view = view([row("codex", "Codex", { ...INSTALLED, signed_in: false, state: "signed_out" })]);
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(await (await findRow("codex")).findByText("Not signed in", { selector: ".pill" })).toBeInTheDocument();
    expect(hub.count("POST", "/api/ai-tools/refresh")).toBe(1);
  });

  it("says plainly when this install has no AI tools, and points to an API key", async () => {
    fakeHub(view([], { available: false, reason: "no helper socket", helper: null }));
    renderPage();
    expect(
      await screen.findByText("This palaia can't use AI tools on its server"),
    ).toBeInTheDocument();
    expect(screen.getByText(/Docker Compose or from an app store/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Choose a model" })).toHaveAttribute(
      "href",
      "/settings/model",
    );
    expect(screen.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();
  });

  it("names the Raspberry Pi's own fix, not the installer, when palaia runs on a Pi", async () => {
    fakeHub(view([], { available: false, reason: "no helper socket", helper: null, install: "pi" }));
    renderPage();
    expect(
      await screen.findByText("This palaia can't use AI tools on its server"),
    ).toBeInTheDocument();
    expect(screen.getByText(/restart the Raspberry Pi/)).toBeInTheDocument();
    expect(screen.getByText(/Settings › Updates/)).toBeInTheDocument();
    expect(screen.queryByText(/installer|Docker Compose/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Choose a model" })).toBeInTheDocument();
  });

  it("keeps the installer hint on installer installs", async () => {
    fakeHub(view([], { available: false, reason: "no helper socket", helper: null, install: "installer" }));
    renderPage();
    expect(await screen.findByText(/the palaia installer sets up/)).toBeInTheDocument();
    expect(screen.queryByText(/Raspberry Pi/)).not.toBeInTheDocument();
  });

  it("names Settings › Updates and the Raspberry Pi in every language's Pi hint", () => {
    const installer = { en: "installer", de: "Installer", es: "instalador", fr: "installateur", it: "installer" };
    for (const [locale, word] of Object.entries(installer)) {
      const t = aiToolsMessages.byLocale[locale as keyof typeof installer];
      const titles = pageTitlesMessages.byLocale[locale as keyof typeof installer];
      expect(t.unavailableTextPi, locale).toContain(`${titles.settings} › ${titles.updates}`);
      expect(t.unavailableTextPi, locale).toContain("Raspberry Pi");
      expect(t.unavailableTextPi, locale).not.toContain(word);
      expect(t.unavailableText, locale).toContain(word);
    }
  });

  it("streams the installer's output without colour codes, then reads the state again", async () => {
    const hub = fakeHub(view([row("codex", "Codex")]));
    renderPage();
    fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Install" }));

    await waitFor(() => expect(hub.count("POST", "/api/ai-tools/codex/install")).toBe(1));
    // The hub refuses a POST under /api/ that is not JSON (security/cross_site.py).
    expect(hub.contentTypes("POST", "/api/ai-tools/codex/install")).toEqual(["application/json"]);
    expect(hub.bodies("POST", "/api/ai-tools/codex/install")).toEqual([{}]);
    await act(async () => {
      hub.line({ type: "output", text: "\u001b[32mDownloading codex 0.171.0\u001b[0m\n" });
    });
    const log = await screen.findByRole("log", { name: "Install output for Codex" });
    await waitFor(() => expect(log).toHaveTextContent("Downloading codex 0.171.0"));
    expect(log.textContent).not.toContain("\u001b");
    expect(screen.getByText("Installing Codex…")).toBeInTheDocument();
    // Other actions wait while it runs.
    expect(rowOf("codex").getByRole("button", { name: "Install" })).toBeDisabled();
    expect(hub.count("GET", "/api/ai-tools")).toBe(1);

    hub.state.view = view([row("codex", "Codex", { ...INSTALLED, signed_in: false, state: "signed_out" })]);
    await act(async () => {
      hub.line({ type: "output", text: "Installed to ~/.local/bin/codex\n" });
      hub.line({ type: "exit", code: 0 });
      hub.end();
    });
    expect(await screen.findByText("Codex is installed.")).toBeInTheDocument();
    expect(log).toHaveTextContent("Installed to ~/.local/bin/codex");
    await waitFor(() => expect(hub.count("GET", "/api/ai-tools")).toBe(2));
    expect(await (await findRow("codex")).findByText("Not signed in", { selector: ".pill" })).toBeInTheDocument();
  });

  it("says when the install failed", async () => {
    const hub = fakeHub(view([row("grok", "Grok Build")]));
    renderPage();
    fireEvent.click(await (await findRow("grok")).findByRole("button", { name: "Install" }));
    await waitFor(() => expect(hub.count("POST", "/api/ai-tools/grok/install")).toBe(1));
    await act(async () => {
      hub.line({ type: "output", text: "glibc too old\n" });
      hub.line({ type: "exit", code: 1 });
      hub.end();
    });
    expect(await screen.findByText("The install didn't finish (exit code 1).")).toBeInTheDocument();
  });

  it("signs in through the terminal: link and code as buttons, typing sent, exit closes and refreshes", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const hub = fakeHub(
      view([row("codex", "Codex", { ...INSTALLED, signed_in: false, state: "signed_out" })]),
    );
    renderPage();
    fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    expect(hub.count("POST", "/api/ws-tickets")).toBe(1);
    expect(hub.bodies("POST", "/api/ws-tickets")).toEqual([{ path: "/api/ai-tools/codex/terminal" }]);
    const socket = FakeWebSocket.instances[0]!;
    expect(socket.url).toBe(`ws://${window.location.host}/api/ai-tools/codex/terminal?ticket=tkt-7f3a`);
    expect(socket.binaryType).toBe("arraybuffer");
    expect(screen.getByText(/device code is turned on in your ChatGPT account's security settings/)).toBeInTheDocument();

    act(() => socket.accept());
    expect(JSON.parse(socket.sent[0]!)).toEqual({ type: "resize", cols: 80, rows: 20 });

    const term = xterm.FakeTerminal.instances.at(-1)!;
    expect(term.opened).toBe(true);
    act(() =>
      socket.output(
        "Follow these steps to sign in with ChatGPT using device code authorization:\r\n" +
          "1. Open this link in your browser and sign in to your account\r\n" +
          "   \u001b[94mhttps://auth.openai.com/codex/device\u001b[0m\r\n" +
          "2. Enter this one-time code (expires in 15 minutes)\r\n" +
          "   \u001b[94mK7QW-3ZRTD\u001b[0m\r\n",
      ),
    );
    // The bytes reach the terminal as they came.
    expect(new TextDecoder().decode(term.writes[0])).toContain("\u001b[94mK7QW-3ZRTD");

    const link = await screen.findByRole("link", { name: "Open link" });
    expect(link).toHaveAttribute("href", "https://auth.openai.com/codex/device");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByTestId("device-code")).toHaveTextContent("K7QW-3ZRTD");
    expect(screen.getByText("Open the link, enter this code.")).toBeInTheDocument();

    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("K7QW-3ZRTD"));

    act(() => term.type("y\r"));
    expect(socket.sent.map((s) => JSON.parse(s))).toContainEqual({ type: "input", data: "y\r" });

    hub.state.view = view([
      row("codex", "Codex", { ...INSTALLED, signed_in: true, state: "signed_in", plan: "Plus", confinement: "passed" }),
    ]);
    act(() => socket.frame({ type: "exit", code: 0, timed_out: false }));

    await waitFor(() => expect(screen.queryByTestId("sign-in-terminal")).not.toBeInTheDocument());
    expect(await (await findRow("codex")).findByText("Signed in", { selector: ".pill" })).toBeInTheDocument();
    expect(hub.count("GET", "/api/ai-tools")).toBe(2);
    expect(socket.readyState).toBe(FakeWebSocket.CLOSED);
    expect(term.disposed).toBe(true);
    expect(screen.getByText("Sign-in for Codex finished.")).toBeInTheDocument();
    // Nothing of the session is kept in the browser.
    expect(setItem).not.toHaveBeenCalled();
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  });

  it("shows the hub's error and keeps the panel until it is closed", async () => {
    const hub = fakeHub(
      view([row("claude", "Claude Code", { ...INSTALLED, signed_in: false, state: "signed_out" })]),
    );
    renderPage();
    fireEvent.click(await (await findRow("claude")).findByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    const socket = FakeWebSocket.instances[0]!;
    expect(screen.getByText(/paste it into the box below and press Enter/)).toBeInTheDocument();
    act(() => socket.accept());
    act(() => socket.frame({ type: "error", message: "The helper is not running." }));
    act(() => socket.close());
    expect(await screen.findByText("The helper is not running.")).toBeInTheDocument();
    expect(screen.getByTestId("sign-in-terminal")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByTestId("sign-in-terminal")).not.toBeInTheDocument());
    await waitFor(() => expect(hub.count("GET", "/api/ai-tools")).toBe(2));
  });

  it("closes the sign-in after 15 minutes at the latest", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fakeHub(view([row("grok", "Grok Build", { ...INSTALLED, signed_in: false, state: "signed_out" })]));
    renderPage();
    fireEvent.click(await (await findRow("grok")).findByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    const socket = FakeWebSocket.instances[0]!;
    act(() => socket.accept());
    await act(() => vi.advanceTimersByTimeAsync(15 * 60 * 1000 + 1));
    expect(screen.queryByTestId("sign-in-terminal")).not.toBeInTheDocument();
    expect(socket.readyState).toBe(FakeWebSocket.CLOSED);
    expect(screen.getByText(/closed after 15 minutes/)).toBeInTheDocument();
  });

  it("signs out after a confirmation", async () => {
    const hub = fakeHub(
      view([
        row("claude", "Claude Code", {
          ...INSTALLED,
          signed_in: true,
          state: "signed_in",
          plan: "Max",
          confinement: "passed",
        }),
      ]),
    );
    renderPage();
    fireEvent.click(await (await findRow("claude")).findByRole("button", { name: "Sign out" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Sign out of Claude Code on the palaia server?")).toBeInTheDocument();
    hub.state.view = view([row("claude", "Claude Code", { ...INSTALLED, signed_in: false, state: "signed_out" })]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign out" }));
    expect(await (await findRow("claude")).findByText("Not signed in", { selector: ".pill" })).toBeInTheDocument();
    expect(hub.count("POST", "/api/ai-tools/claude/sign-out")).toBe(1);
  });

  describe("errors from the server", () => {
    const signedOut = () =>
      view([row("codex", "Codex", { ...INSTALLED, signed_in: false, state: "signed_out" })]);

    it("shows the code's own message when the hub sends no detail", async () => {
      const hub = fakeHub(view([row("codex", "Codex")]));
      hub.state.refusals.set("POST /api/ai-tools/codex/install", { status: 409, body: { code: "busy" } });
      renderPage();
      fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Install" }));
      expect(
        await screen.findByText(
          "palaia is already installing or signing in to this tool. Wait until that finishes.",
        ),
      ).toBeInTheDocument();
    });

    it("shows the hub's detail as it is when there is one", async () => {
      const hub = fakeHub(view([row("codex", "Codex")]));
      hub.state.refusals.set("POST /api/ai-tools/codex/install", {
        status: 409,
        body: { code: "busy", detail: "Codex is being installed in another tab." },
      });
      renderPage();
      fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Install" }));
      expect(await screen.findByText("Codex is being installed in another tab.")).toBeInTheDocument();
      expect(screen.queryByText(/already installing or signing in/)).not.toBeInTheDocument();
    });

    it("explains a sign-out the tool does not offer", async () => {
      const hub = fakeHub(
        view([
          row("claude", "Claude Code", { ...INSTALLED, signed_in: true, state: "signed_in", confinement: "passed" }),
        ]),
      );
      hub.state.refusals.set("POST /api/ai-tools/claude/sign-out", { status: 409, body: { code: "unsupported" } });
      renderPage();
      fireEvent.click(await (await findRow("claude")).findByRole("button", { name: "Sign out" }));
      fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Sign out" }));
      expect(
        await screen.findByText("This tool has no sign-out command; sign out inside the tool itself."),
      ).toBeInTheDocument();
    });

    it("turns a terminal error frame's code into its message, and an unknown code into a general one", async () => {
      fakeHub(signedOut());
      const first = renderPage();
      fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Sign in" }));
      await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
      act(() => FakeWebSocket.instances[0]!.accept());
      act(() => FakeWebSocket.instances[0]!.frame({ type: "error", code: "start_failed" }));
      expect(await screen.findByText("The tool could not be started on the server.")).toBeInTheDocument();
      first.unmount();

      renderPage();
      fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Sign in" }));
      await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(2));
      act(() => FakeWebSocket.instances[1]!.accept());
      act(() => FakeWebSocket.instances[1]!.frame({ type: "error", code: "no_such_code" }));
      expect(
        await screen.findByText("Something went wrong with the AI tools on the server. Check again in a moment."),
      ).toBeInTheDocument();
    });

    it("says a refused sign-in in German for a German browser", async () => {
      Object.defineProperty(navigator, "languages", { value: ["de-DE", "en"], configurable: true });
      try {
        fakeHub(signedOut());
        renderPage();
        fireEvent.click(await (await findRow("codex")).findByRole("button", { name: "Anmelden" }));
        await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
        act(() => FakeWebSocket.instances[0]!.accept());
        act(() => FakeWebSocket.instances[0]!.frame({ type: "error", code: "busy" }));
        expect(
          await screen.findByText(
            "palaia installiert dieses Werkzeug schon oder meldet es gerade an. Warte, bis das fertig ist.",
          ),
        ).toBeInTheDocument();
      } finally {
        Object.defineProperty(navigator, "languages", { value: ["en-US", "en"], configurable: true });
      }
    });

    it("shows why Check again failed, above the list it keeps", async () => {
      const hub = fakeHub(view([row("codex", "Codex")]));
      renderPage();
      await findRow("codex");
      hub.state.refusals.set("POST /api/ai-tools/refresh", { status: 503, body: { code: "internal" } });
      fireEvent.click(screen.getByRole("button", { name: "Check again" }));
      expect(
        await screen.findByText("The helper on the server ran into an error. Check again in a moment."),
      ).toBeInTheDocument();
      expect(screen.getByTestId("ai-tool-codex")).toBeInTheDocument();
    });
  });
});
