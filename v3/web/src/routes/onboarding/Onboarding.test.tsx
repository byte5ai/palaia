/**
 * The first-run setup against a fake hub that keeps real state: the wizard's
 * position and ticks must come from `/api/setup`, a reload must resume where
 * the hub stands, and the cloud path must use the public address, never the
 * dashboard's own origin (issues 559, 561, 562, 563, 565).
 */
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import ts from "typescript";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { connectPanelMessages } from "../../components/ConnectPanel.messages";
import { ToastProvider } from "../../components/Toast";
import type { SelfTestResult, SetupStatus, SignedInApp, TokenInfo } from "../../lib/api/client";
import { CLAUDE_CODE_CLIENT_ID } from "../../lib/clients";
import { clientMessages } from "../../lib/clients.messages";
import { formatMessages } from "../../lib/format.messages";
import { BrowserLocaleProvider } from "../../lib/LocaleProvider";
import { cloudStepMessages } from "./CloudStep.messages";
import { connectStepMessages } from "./ConnectStep.messages";
import { Onboarding } from "./Onboarding";
import { onboardingMessages } from "./Onboarding.messages";

const PUBLIC = "https://palaia.tail1234.ts.net";

function freshStatus(overrides: Partial<SetupStatus> = {}): SetupStatus {
  return {
    completed: false,
    goal: null,
    skipped: [],
    owner_configured: false,
    vaults: [],
    profiles: [],
    mode: "locked",
    sign_in_active: false,
    issuer: null,
    configured_mode: "locked",
    configured_sign_in: false,
    configured_issuer: null,
    // As a set-up palaia has it: the dashboard asks once sign-in runs.
    dashboard_sign_in: overrides.sign_in_active ?? false,
    configured_dashboard_sign_in: overrides.configured_sign_in ?? false,
    public_url: null,
    cloud_url_hint: PUBLIC,
    restart_required: false,
    restart_supported: true,
    cloud_ready: false,
    cloud_verified: false,
    client_connected: false,
    first_memory_saved: false,
    problems: [],
    problem_pages: {},
    ...overrides,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

/** A hub in memory: the endpoints the wizard uses change `state` the way the
 * real ones change the hub. */
function fakeHub(initial: SetupStatus) {
  // `unreachable`: how many self-tests fail before the address answers (a
  // new tunnel or Funnel address that is not reachable yet).
  const state = {
    status: initial,
    unreachable: 0,
    // What the self-test answers once the address is reachable; a test can
    // replace it (a check that fails, an address that is refused).
    selfTest: null as SelfTestResult | null,
    tokens: [] as TokenInfo[],
    signIns: [] as SignedInApp[],
  };
  const calls: Call[] = [];
  const json = (body: unknown, status = 200) =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
    );
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://100.64.0.1:8420");
    const method = (init?.method ?? "GET").toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: url.pathname, body });
    const s = state.status;
    switch (`${method} ${url.pathname}`) {
      case "GET /api/setup":
        return json(s);
      case "PUT /api/setup":
        state.status = { ...s, ...body };
        return json(state.status);
      case "POST /api/vaults":
        state.status = { ...s, vaults: [body.key], profiles: ["default"] };
        return json({ key: body.key }, 201);
      case "POST /api/auth/owner":
        state.status = { ...s, owner_configured: true };
        return json({ configured: true }, 201);
      case "POST /api/mode":
        // As the real one: outside Private, sign-in needs a public address.
        if (
          (body.mode ?? s.configured_mode) !== "locked" &&
          body.oauth_issuer?.startsWith("http://")
        )
          return json({ detail: "the sign-in address must be an https:// URL" }, 422);
        state.status = {
          ...s,
          configured_mode: body.mode ?? s.configured_mode,
          configured_sign_in: body.oauth_enabled ?? s.configured_sign_in,
          configured_issuer: body.oauth_issuer ?? s.configured_issuer,
          configured_dashboard_sign_in:
            body.dashboard_require_sign_in ??
            (body.mode === "cloud" ? true : s.configured_dashboard_sign_in),
          public_url: body.public_url ?? s.public_url,
          restart_required: true,
        };
        return json({ restart_required: true });
      case "POST /api/hub/restart":
        return json({ restarting: true }, 202);
      case "GET /api/auth/tokens":
        return json(state.tokens);
      case "GET /api/auth/sign-ins":
        return s.sign_in_active ? json(state.signIns) : json({ detail: "Not Found" }, 404);
      case "POST /api/auth/tokens": {
        const info: TokenInfo = {
          id: `tok_${state.tokens.length + 1}`,
          name: body.name,
          profile: body.profile,
          scopes: body.scopes ?? [],
          created_at: "2026-11-29T10:00:00Z",
          revoked_at: null,
          last_used_at: null,
        };
        state.tokens.push(info);
        return json({ info, token: `plt_test_key${state.tokens.length > 1 ? state.tokens.length : ""}` }, 201);
      }
      case "GET /api/gateway/profiles":
        return json([
          {
            path: "default",
            label: null,
            vaults: s.vaults,
            stash: false,
            telegram: false,
            hidden_tools: [],
            semantic_routing: false,
            tool_count: 12,
            upstreams: [],
            managed: false,
          },
        ]);
      case "POST /api/exposure/selftest": {
        // As the hub answers: each result in English, and as a code with
        // the values it names (issue 734).
        const metadata = `${body.public_url}/.well-known/oauth-authorization-server`;
        if (state.unreachable > 0) {
          state.unreachable -= 1;
          const detail = `nothing answered at ${metadata} within 8s.`;
          const params = { url: metadata, seconds: "8" };
          return json({
            checked_url: body.public_url,
            reachable: false,
            status_code: null,
            latency_ms: null,
            error: detail,
            error_code: "no_answer",
            error_params: params,
            checks: [{ id: "discovery", passed: false, detail, code: "no_answer", params }],
          });
        }
        if (state.selfTest) return json(state.selfTest);
        state.status = { ...s, cloud_verified: true };
        return json({
          checked_url: body.public_url,
          reachable: true,
          status_code: 200,
          latency_ms: 80,
          error: "",
          error_code: null,
          error_params: {},
          checks: [
            {
              id: "discovery",
              passed: true,
              detail: `sign-in details found for ${body.public_url}.`,
              code: "signin_found",
              params: { issuer: body.public_url },
            },
            {
              id: "mcp",
              passed: true,
              detail: "the AI connection answers and asks for sign-in.",
              code: "ai_connection_answers",
              params: {},
            },
            {
              id: "admin_private",
              passed: true,
              detail: "the admin API stays private.",
              code: "stays_private",
              params: {},
            },
            {
              id: "dashboard_private",
              passed: true,
              detail: "the dashboard stays private.",
              code: "stays_private",
              params: {},
            },
          ],
        });
      }
      default:
        if (method === "DELETE" && url.pathname.startsWith("/api/auth/tokens/")) {
          const id = decodeURIComponent(url.pathname.split("/").pop()!);
          state.tokens = state.tokens.map((t) =>
            t.id === id ? { ...t, revoked_at: "2026-11-29T10:05:00Z" } : t,
          );
          return Promise.resolve(new Response(null, { status: 204 }));
        }
        return json({ detail: "not in this fake" }, 404);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
  return { state, calls };
}

function renderWizard(at = "/onboarding") {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <ToastProvider>
        <Onboarding />
      </ToastProvider>
    </MemoryRouter>,
    { wrapper: BrowserLocaleProvider },
  );
}

function rail() {
  return within(screen.getByRole("list", { name: /^steps$/i }));
}

describe("first-run setup", () => {
  beforeEach(() => {
    vi.useRealTimers();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("starts with the goal, recommends cloud access, and stores the choice on the hub", async () => {
    const hub = fakeHub(freshStatus());
    renderWizard();

    expect(
      await screen.findByRole("heading", {
        name: /how do you want to use palaia/i,
      }),
    ).toBeInTheDocument();
    const cloud = screen.getByRole("radio", {
      name: /with chatgpt and claude/i,
    });
    expect(cloud).toHaveAttribute("aria-checked", "true");
    expect(within(cloud).getByText(/recommended/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
    expect(
      await screen.findByRole("heading", { name: /create your first memory/i }),
    ).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/setup",
      body: { goal: "cloud" },
    });
  });

  it("marks the optional fields, uses a neutral example and sends no empty description", async () => {
    const hub = fakeHub(freshStatus({ goal: "cloud" }));
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /create your first memory/i }),
    ).toBeInTheDocument();
    const purpose = screen.getByLabelText(/what it's for/i);
    expect(screen.getAllByText("Optional").length).toBeGreaterThanOrEqual(1);
    expect(purpose).toHaveAttribute(
      "placeholder",
      "Projects, decisions and notes",
    );
    expect(document.body.textContent).not.toMatch(/byte5/i);

    fireEvent.click(screen.getByRole("button", { name: /create memory/i }));
    expect(
      await screen.findByRole("heading", { name: /create your account/i }),
    ).toBeInTheDocument();
    const create = hub.calls.find((c) => c.path === "/api/vaults");
    expect(create?.body).toEqual({ key: "work", template: false });
  });

  it("ticks a step only when the hub has it, and resumes there after a reload", async () => {
    fakeHub(
      freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }),
    );
    const first = renderWizard();

    // The memory exists, the account does not: the wizard opens at the
    // account, with the memory ticked and the account not.
    expect(
      await screen.findByRole("heading", { name: /create your account/i }),
    ).toBeInTheDocument();
    expect(
      rail().getByRole("button", { name: /your first memory \(done\)/i }),
    ).toBeInTheDocument();
    expect(
      rail().queryByRole("button", { name: /your account \(done\)/i }),
    ).not.toBeInTheDocument();

    first.unmount();
    renderWizard();
    expect(
      await screen.findByRole("heading", { name: /create your account/i }),
    ).toBeInTheDocument();
  });

  it("creates the account before cloud access, then turns cloud on with the public address", async () => {
    const hub = fakeHub(
      freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }),
    );
    const first = renderWizard();

    await screen.findByRole("heading", { name: /create your account/i });
    fireEvent.change(screen.getByLabelText(/^username/i), {
      target: { value: "owner" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "a-long-passphrase" },
    });
    fireEvent.change(screen.getByLabelText(/repeat the password/i), {
      target: { value: "a-long-passphrase" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    expect(
      await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i }),
    ).toBeInTheDocument();
    // The dashboard is set to ask for the account before the account exists,
    // so nothing that happens later leaves an account nobody is asked for.
    expect(hub.calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      "/api/mode",
      "/api/auth/owner",
    ]);
    expect(hub.calls.find((c) => c.path === "/api/mode")?.body).toEqual({
      oauth_enabled: true,
      oauth_issuer: window.location.origin,
      dashboard_require_sign_in: true,
    });
    first.unmount();

    // The restart applied it; the browser is still signed in.
    hub.state.status = {
      ...hub.state.status,
      sign_in_active: true,
      dashboard_sign_in: true,
      restart_required: false,
    };
    hub.calls.length = 0;
    renderWizard();
    expect(
      await screen.findByRole("heading", { name: /turn on cloud access/i }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/public address/i)).toHaveValue(PUBLIC);

    fireEvent.click(
      screen.getByRole("button", { name: /turn on cloud access/i }),
    );
    expect(
      await screen.findByRole("heading", {
        name: /restart palaia to turn on cloud access/i,
      }),
    ).toBeInTheDocument();
    const mode = hub.calls.find((c) => c.path === "/api/mode");
    expect(mode?.body).toEqual({
      mode: "cloud",
      oauth_enabled: true,
      oauth_issuer: PUBLIC,
      public_url: PUBLIC,
      tunnel: "tailscale",
    });
    expect(JSON.stringify(mode?.body)).not.toContain(window.location.origin);
    // The step itself says what the restart does: one click restarts,
    // without a second "Restart palaia?" question.
    fireEvent.click(screen.getByRole("button", { name: /restart palaia/i }));
    await waitFor(() =>
      expect(
        hub.calls.some((c) => c.method === "POST" && c.path === "/api/hub/restart"),
      ).toBe(true),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("creates the account with cloud mode set by hand and leaves sign-in to the cloud step (issue 1432)", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        mode: "cloud",
        configured_mode: "cloud",
      }),
    );
    renderWizard();
    await screen.findByRole("heading", { name: /create your account/i });
    fireEvent.change(screen.getByLabelText(/^username/i), { target: { value: "owner" } });
    for (const label of [/^password/i, /repeat the password/i])
      fireEvent.change(screen.getByLabelText(label), { target: { value: "a-long-passphrase" } });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    fireEvent.click(await screen.findByRole("button", { name: /turn on cloud access/i }));
    await screen.findByRole("heading", { name: /restart palaia to turn on cloud access/i });

    const sent = hub.calls.filter((c) => c.method === "POST");
    expect(sent.map((c) => c.path)).toEqual(["/api/auth/owner", "/api/mode"]);
    expect(sent[1]!.body).toMatchObject({ oauth_enabled: true, oauth_issuer: PUBLIC });
    expect(hub.state.status.configured_dashboard_sign_in).toBe(true);
  });

  it("still wants the sign-in restart after Not now for cloud access (issue 1364)", async () => {
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        configured_sign_in: true,
        restart_required: true,
      }),
    );
    renderWizard("/onboarding?step=cloud");

    fireEvent.click(await screen.findByRole("button", { name: /not now/i }));
    expect(
      await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i }),
    ).toBeInTheDocument();
  });

  it("says when an account exists that the dashboard doesn't ask for, and offers the switch (issue 1364)", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["cloud", "client"],
        owner_configured: true,
      }),
    );
    renderWizard();

    // The last page doesn't call it done, and nothing was switched silently.
    const row = (await screen.findByText(/set up, but the dashboard doesn't ask for it/i)).closest("li")!;
    expect(within(row).queryByText("Done")).not.toBeInTheDocument();
    expect(hub.calls.some((c) => c.path === "/api/mode")).toBe(false);

    fireEvent.click(rail().getByRole("button", { name: /your account/i }));
    fireEvent.click(await screen.findByRole("button", { name: /turn on dashboard sign-in/i }));
    expect(
      await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i }),
    ).toBeInTheDocument();
  });

  it("refuses a plain http address before sending anything", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        cloud_url_hint: null,
      }),
    );
    renderWizard();

    const field = await screen.findByLabelText(/public address/i);
    fireEvent.change(field, { target: { value: "http://100.64.0.1:8420" } });
    fireEvent.blur(field);
    expect(
      screen.getByText(/use the https:\/\/ address only/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /turn on cloud access/i }),
    ).toBeDisabled();
    expect(hub.calls.some((c) => c.path === "/api/mode")).toBe(false);
  });

  it("without an address, offers the installer line for a server without a terminal", async () => {
    // Issue 649: the Funnel command needs a shell on the server; rerunning
    // the installer in the provider's web console turns cloud access on too.
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        cloud_url_hint: null,
      }),
    );
    renderWizard();

    fireEvent.click(await screen.findByText(/i don't have an address yet/i));
    expect(
      screen.getByText("curl -fsSL https://get.palaia.ai | PALAIA_CLOUD=1 sh"),
    ).toBeInTheDocument();
    expect(screen.getByText(/provider’s web console/i)).toBeInTheDocument();
    expect(screen.getByText(/add funnel to policy/i)).toBeInTheDocument();
  });

  it("says when palaia was started without the port a tunnel needs", async () => {
    // Issue 1395: the Docker Desktop command published port 8420 only.
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        cloud_url_hint: null,
        cloud_port_commands: ["docker run check", "docker run -p 127.0.0.1:8422:8422 palaia"],
      }),
    );
    renderWizard();

    expect(await screen.findByText(/port 8422 is probably closed/i)).toBeInTheDocument();
    // Issue 1431: the port check is a step of its own, before anything goes.
    const steps = screen.getByText("docker run check").closest("ol")!;
    expect(within(steps).getAllByRole("listitem").map((step) => step.textContent)).toEqual([
      "docker run check",
      "docker run -p 127.0.0.1:8422:8422 palaia",
    ]);
    expect(screen.getByText(/if you changed a name, port or volume/i)).toBeInTheDocument();
  });

  it("after the restart, checks the public address and then offers the Claude app", async () => {
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        mode: "cloud",
        configured_mode: "cloud",
        sign_in_active: true,
        configured_sign_in: true,
        issuer: PUBLIC,
        configured_issuer: PUBLIC,
        public_url: PUBLIC,
        cloud_ready: true,
      }),
    );
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /cloud access works/i }),
    ).toBeInTheDocument();
    expect(screen.getByText("Dashboard stays private")).toBeInTheDocument();
    // Issue 734: each result worded by the page from the hub's code.
    expect(screen.getByText(`Sign-in details found for ${PUBLIC}.`)).toBeInTheDocument();
    expect(
      screen.getByText("The AI connection answers and asks for sign-in."),
    ).toBeInTheDocument();
    expect(screen.getByText("The admin area stays private.")).toBeInTheDocument();
    expect(screen.getByText("The dashboard stays private.")).toBeInTheDocument();
  });

  it("says in plain words why an address can't be checked, after checking for a while", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const hub = fakeHub(
        freshStatus({
          goal: "cloud",
          vaults: ["work"],
          profiles: ["default"],
          owner_configured: true,
          mode: "cloud",
          configured_mode: "cloud",
          sign_in_active: true,
          configured_sign_in: true,
          issuer: PUBLIC,
          configured_issuer: PUBLIC,
          public_url: PUBLIC,
          cloud_ready: true,
        }),
      );
      const host = new URL(PUBLIC).hostname;
      hub.state.selfTest = {
        checked_url: PUBLIC,
        reachable: false,
        status_code: null,
        latency_ms: null,
        error:
          `${host} does not lead anywhere yet (its name does not resolve). A new public ` +
          "address can take a few minutes. Check again shortly.",
        error_code: "not_resolving",
        error_params: { host },
        checks: [],
      };
      renderWizard();

      expect(await screen.findByText(/not reachable yet/i)).toBeInTheDocument();
      // palaia checks by itself for three minutes, then says what is wrong.
      await vi.advanceTimersByTimeAsync(190_000);
      expect(await screen.findByText("Not working yet")).toBeInTheDocument();
      expect(
        screen.getByText(
          `${host} doesn't lead anywhere yet (its name is not known yet). A new public ` +
            "address can take a few minutes. Check again shortly.",
        ),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps checking a new public address by itself until it answers", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const hub = fakeHub(
        freshStatus({
          goal: "cloud",
          vaults: ["work"],
          profiles: ["default"],
          owner_configured: true,
          mode: "cloud",
          configured_mode: "cloud",
          sign_in_active: true,
          configured_sign_in: true,
          issuer: PUBLIC,
          configured_issuer: PUBLIC,
          public_url: PUBLIC,
          cloud_ready: true,
        }),
      );
      hub.state.unreachable = 1;
      renderWizard();

      expect(await screen.findByText(/not reachable yet/i)).toBeInTheDocument();
      expect(screen.queryByText(/not working yet/i)).not.toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(10_000);
      expect(
        await screen.findByRole("heading", { name: /cloud access works/i }),
      ).toBeInTheDocument();
      expect(
        hub.calls.filter((c) => c.path === "/api/exposure/selftest"),
      ).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers the Claude app and ChatGPT first for the cloud goal, ready with the public address", async () => {
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        mode: "cloud",
        configured_mode: "cloud",
        sign_in_active: true,
        configured_sign_in: true,
        issuer: PUBLIC,
        configured_issuer: PUBLIC,
        public_url: PUBLIC,
        cloud_ready: true,
        cloud_verified: true,
      }),
    );
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /connect your ai app/i }),
    ).toBeInTheDocument();
    const apps = screen.getAllByRole("radio").map((r) => r.textContent ?? "");
    expect(apps[0]).toMatch(/^Claude/);
    expect(apps[1]).toMatch(/^ChatGPT/);
    expect(apps.some((a) => /Claude Code CLI/.test(a))).toBe(true);
    expect(screen.getByText(`${PUBLIC}/mcp/default`)).toBeInTheDocument();
    // Issue 734: each card says when it is the one; with cloud access the
    // Claude connector covers Claude Desktop, so the extension is not needed.
    expect(apps[0]).toContain("For Claude on the web, in Claude Desktop and on your phone.");
    expect(apps.find((a) => a.startsWith("Claude Desktop"))).toContain(
      "Only needed without cloud access.",
    );
    expect(apps.every((a) => /For |Only needed/.test(a))).toBe(true);
    // The address names the tool set, not a memory.
    expect(
      screen.getByText(
        "“default” in the address is palaia's default tool set, not a memory. It includes all " +
          "your memories, unless you change that under Settings › Advanced.",
      ),
    ).toBeInTheDocument();
    // Issue 714: Claude's menu as Anthropic's help pages name it today.
    expect(screen.getByText(/open customize → connectors\./i)).toBeInTheDocument();
    expect(screen.queryByText(/settings → connectors/i)).not.toBeInTheDocument();

    // Issue 648: ChatGPT's steps follow OpenAI's current flow (Plugins, no
    // developer mode) and say up front which plans can save notes.
    fireEvent.click(screen.getAllByRole("radio").find((r) => /^ChatGPT/.test(r.textContent ?? ""))!);
    expect(screen.getByText(/open plugins, click \+, then add custom mcp server/i)).toBeInTheDocument();
    expect(screen.queryByText(/developer mode/i)).not.toBeInTheDocument();
    expect(screen.getByText(/For personal plans, use Codex/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "ChatGPT desktop / Codex" }));
    expect(screen.getByRole("heading", { name: "Connect ChatGPT desktop / Codex" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create access key" })).not.toBeInTheDocument();
    expect(screen.getByText(`${PUBLIC}/mcp/default`)).toBeInTheDocument();
    expect(screen.getByText(/choose Authenticate and allow access/)).toBeInTheDocument();
  });

  it("offers Add to Claude with the public address only, and not before cloud access works", async () => {
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        mode: "cloud",
        configured_mode: "cloud",
        sign_in_active: true,
        configured_sign_in: true,
        issuer: PUBLIC,
        configured_issuer: PUBLIC,
        public_url: PUBLIC,
        cloud_ready: true,
        cloud_verified: true,
      }),
    );
    renderWizard();

    const button = await screen.findByRole("link", { name: "Add to Claude" });
    expect(button).toHaveAttribute(
      "href",
      "https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=palaia" +
        `&connectorUrl=${encodeURIComponent(`${PUBLIC}/mcp/default`)}`,
    );
    expect(decodeURIComponent(button.getAttribute("href")!)).not.toContain(
      window.location.origin,
    );
    // The copy-the-address way stays beside it.
    expect(screen.getByText(`${PUBLIC}/mcp/default`)).toBeInTheDocument();
  });

  // Issue 703: Claude Code signs in with the palaia account once cloud
  // access works, so the person pastes no key at all.
  it("lets Claude Code sign in with the palaia account once cloud access works", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const hub = fakeHub(
        freshStatus({
          goal: "cloud",
          vaults: ["work"],
          profiles: ["default"],
          owner_configured: true,
          mode: "cloud",
          configured_mode: "cloud",
          sign_in_active: true,
          configured_sign_in: true,
          issuer: PUBLIC,
          configured_issuer: PUBLIC,
          public_url: PUBLIC,
          cloud_ready: true,
          cloud_verified: true,
        }),
      );
      renderWizard();
      await screen.findByRole("heading", { name: /connect your ai app/i });
      fireEvent.click(screen.getByRole("radio", { name: /^Claude Code CLI/ }));

      const command = await screen.findByText(/^claude mcp remove --scope local palaia/);
      expect(command.textContent).toBe(
        [
          "claude mcp remove --scope local palaia",
          "claude mcp remove --scope user palaia",
          `claude mcp add --transport http --scope user palaia ${PUBLIC}/mcp/default/`,
          "claude mcp login palaia",
        ].join("\n"),
      );
      expect(screen.getByText("Waiting for Claude Code CLI …")).toBeInTheDocument();
      expect(hub.calls.some((c) => c.method === "POST" && c.path === "/api/auth/tokens")).toBe(false);

      // Claude Code finishes signing in.
      hub.state.signIns = [
        {
          client_id: CLAUDE_CODE_CLIENT_ID,
          client_name: "Claude Code",
          profile: "default",
          signed_in_at: new Date().toISOString(),
        },
      ];
      await vi.advanceTimersByTimeAsync(10_000);
      expect(await screen.findByText("Connected", { selector: ".pill" })).toBeInTheDocument();
      expect(screen.queryByText(/Waiting for/)).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  // Issue 703: palaia had seen a request (the hub-wide "first request"
  // milestone stays set), and the old key's last request said "Connected"
  // while the replaced key never arrived. The step now waits for the new key.
  it("after replacing Claude Code's key, waits for the new key, not the old request", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
        client_connected: true,
      }),
    );
    hub.state.tokens = [
      {
        id: "tok_old",
        name: "Claude Code CLI",
        profile: "default",
        scopes: [],
        created_at: "2026-11-29T09:00:00Z",
        revoked_at: null,
        last_used_at: new Date(Date.now() - 120_000).toISOString(),
      },
    ];
    renderWizard("/onboarding?step=connect");
    await screen.findByRole("heading", { name: /connect your ai app/i });
    fireEvent.click(screen.getByRole("radio", { name: /^Claude Code CLI/ }));
    expect(await screen.findByText("Last request 2 min ago")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Replace access key" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace access key" }));

    const command = await screen.findByText(/^claude mcp remove[^]*Bearer plt_test_key2"/);
    expect(command.textContent).toMatch(/^claude mcp remove --scope local palaia\nclaude mcp remove --scope user palaia\n/);
    expect(screen.getByText("Waiting for Claude Code CLI …")).toBeInTheDocument();
    expect(screen.queryByText("Connected", { selector: ".pill" })).not.toBeInTheDocument();
    await waitFor(() =>
      expect(hub.state.tokens.find((t) => t.id === "tok_old")?.revoked_at).not.toBeNull(),
    );
  });

  it("shows no Add to Claude link while cloud access is off", async () => {
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /connect your ai app/i }),
    ).toBeInTheDocument();
    const claude = screen
      .getAllByRole("radio")
      .find((r) => /^Claude(?! Desktop| Code)/.test(r.textContent ?? ""));
    fireEvent.click(claude!);
    expect(
      screen.getByRole("button", { name: /turn on cloud access/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Add to Claude" }),
    ).not.toBeInTheDocument();
  });

  it.each([
    [false, "Open the file. Claude Desktop shows palaia's address and a new access key."],
    [true, "Open the file. Claude Desktop shows palaia's address."],
  ])(
    "names a new access key for the extension only when it carries one (issue 1059, sign-in %s)",
    async (signIn, open) => {
      fakeHub(
        freshStatus({
          goal: "private",
          vaults: ["work"],
          profiles: ["default"],
          owner_configured: signIn,
          sign_in_active: signIn,
          configured_sign_in: signIn,
          skipped: signIn ? [] : ["account"],
        }),
      );
      renderWizard();

      await screen.findByRole("heading", { name: /connect your ai app/i });
      fireEvent.click(
        screen.getAllByRole("radio").find((r) => /^Claude Desktop/.test(r.textContent ?? ""))!,
      );
      expect(await screen.findByText(open)).toBeInTheDocument();
      if (signIn) {
        expect(screen.getByText(/a browser window opens/)).toBeInTheDocument();
      } else {
        expect(screen.getByText("Click Install.")).toBeInTheDocument();
      }
    },
  );

  it("keeps a private hub's cloud apps visible but says what they need", async () => {
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /connect your ai app/i }),
    ).toBeInTheDocument();
    const claude = screen
      .getAllByRole("radio")
      .find((r) => /^Claude(?! Desktop| Code)/.test(r.textContent ?? ""));
    expect(claude).toHaveTextContent(/needs cloud access/i);
    // Issue 734: without cloud access, the extension is Claude Desktop's way in.
    const desktop = screen
      .getAllByRole("radio")
      .find((r) => /^Claude Desktop/.test(r.textContent ?? ""));
    expect(desktop).toHaveTextContent("For Claude Desktop without cloud access.");
    expect(screen.queryByText(/only needed without cloud access/i)).not.toBeInTheDocument();
    fireEvent.click(claude!);
    expect(
      screen.getByRole("button", { name: /turn on cloud access/i }),
    ).toBeInTheDocument();
    expect(
      rail().getByRole("button", { name: /your account \(skipped\)/i }),
    ).toBeInTheDocument();
  });

  it("finishes into Home and remembers it on the hub", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        sign_in_active: true,
        configured_sign_in: true,
        client_connected: true,
      }),
    );
    renderWizard();

    expect(
      await screen.findByRole("heading", { name: /you're set up/i }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /open palaia/i }));
    await waitFor(() =>
      expect(hub.calls).toContainEqual({
        method: "PUT",
        path: "/api/setup",
        body: { completed: true },
      }),
    );
  });

  it("a private account keeps its step open until sign-in is on, through the restart", async () => {
    const hub = fakeHub(
      freshStatus({ goal: "private", vaults: ["work"], profiles: ["default"] }),
    );
    const first = renderWizard();

    await screen.findByRole("heading", { name: /create your account/i });
    fireEvent.change(screen.getByLabelText(/^username/i), { target: { value: "owner" } });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "a-long-passphrase" },
    });
    fireEvent.change(screen.getByLabelText(/repeat the password/i), {
      target: { value: "a-long-passphrase" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    expect(
      await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i }),
    ).toBeInTheDocument();
    expect(hub.state.status.owner_configured).toBe(true);
    expect(hub.state.status.configured_sign_in).toBe(true);

    // A reload before the restart opens there again, not past it.
    first.unmount();
    renderWizard();
    expect(
      await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i }),
    ).toBeInTheDocument();
  });

  it("choosing private after cloud access was turned on turns it off and shows the restart", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        mode: "cloud",
        configured_mode: "cloud",
        sign_in_active: true,
        configured_sign_in: true,
        issuer: PUBLIC,
        configured_issuer: PUBLIC,
        public_url: PUBLIC,
        cloud_ready: true,
        cloud_verified: true,
        client_connected: true,
      }),
    );
    renderWizard();

    await screen.findByRole("heading", { name: /you're set up/i });
    fireEvent.click(rail().getByRole("button", { name: /how you'll use palaia/i }));
    fireEvent.click(await screen.findByRole("radio", { name: /only on my own devices/i }));
    expect(screen.getByText(/this turns off access from the internet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));

    await waitFor(() =>
      expect(hub.calls).toContainEqual({
        method: "POST",
        path: "/api/mode",
        // As Settings › Switch to Private sends it (issue 588): the sign-in
        // server moves off the public address, which answers nothing in Private.
        body: {
          mode: "locked",
          dashboard_require_sign_in: true,
          oauth_issuer: window.location.origin,
        },
      }),
    );
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/setup", body: { goal: "private" } });
    expect(hub.state.status.configured_mode).toBe("locked");
    expect(await screen.findByText(/restart palaia to apply your changes/i)).toBeInTheDocument();
    expect(screen.getByText(/can still be reached from the internet/i)).toBeInTheDocument();
  });

  it("keeps cloud access when the goal stays cloud", async () => {
    const hub = fakeHub(
      freshStatus({ goal: null, configured_mode: "cloud", configured_sign_in: true }),
    );
    renderWizard();

    await screen.findByRole("heading", { name: /how do you want to use palaia/i });
    expect(screen.queryByText(/this turns off access from the internet/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
    await screen.findByRole("heading", { name: /create your first memory/i });
    expect(hub.calls.some((c) => c.path === "/api/mode")).toBe(false);
  });

  it("opens the step a link asks for, also one skipped before", async () => {
    fakeHub(
      freshStatus({
        completed: true,
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
        client_connected: true,
      }),
    );
    const first = renderWizard();
    // Without the link: every step is done or skipped.
    await screen.findByRole("heading", { name: /you're set up/i });
    first.unmount();

    renderWizard("/onboarding?step=account");
    expect(
      await screen.findByRole("heading", { name: /create your account/i }),
    ).toBeInTheDocument();
  });

  it("names its own browser tab", async () => {
    fakeHub(freshStatus({}));
    document.title = "Overview · palaia";
    renderWizard();
    await screen.findByRole("heading", { level: 1 });
    expect(document.title).toBe("Set up · palaia");
  });

  it("Skip for now without a first request saves the step for later and moves on", async () => {
    const hub = fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();

    await screen.findByRole("heading", { name: /connect your ai app/i });
    const skip = screen.getByRole("button", { name: /^skip for now$/i });
    // One filled button per view: the selected app's own action is it.
    expect(skip).not.toHaveClass("btn--primary");
    fireEvent.click(skip);

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/setup",
      body: { skipped: ["account", "client"] },
    });
  });
});

// ------------------------------------------------- language and account form

/** The browser's language list, as `navigator.languages` reports it. */
function prefer(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

/** The catalogs of everything the wizard shows, also on its connect step:
 * the app list and the panel for an app on the private network. */
const WIZARD_CATALOGS = [
  onboardingMessages,
  cloudStepMessages,
  connectStepMessages,
  connectPanelMessages,
  clientMessages,
  formatMessages,
];

/** Every English text of the wizard's catalogs whose German differs: each
 * text and each numbered step whole, and the fixed parts of a text built
 * from values (at least 12 characters, so a short word that German shares
 * does not count). */
function englishOnlyTexts(): { whole: Set<string>; parts: Set<string> } {
  const whole = new Set<string>();
  const parts = new Set<string>();
  const hole = "\u0001";
  const fixedParts = (fn: (...args: unknown[]) => unknown): string[] => {
    const out = fn(...Array<string>(fn.length).fill(hole));
    return typeof out === "string" ? out.split(hole).map((part) => part.trim()) : [];
  };
  for (const { byLocale } of WIZARD_CATALOGS) {
    const de = byLocale.de as Record<string, unknown>;
    for (const [key, value] of Object.entries(byLocale.en)) {
      const german = de[key];
      if (typeof value === "string" && value !== german && value.length > 3) whole.add(value);
      if (Array.isArray(value)) {
        for (const step of value as string[]) {
          if (!(german as string[]).includes(step)) whole.add(step);
        }
      }
      if (typeof value === "function") {
        const germanParts = fixedParts(german as (...args: unknown[]) => unknown).join(hole);
        for (const part of fixedParts(value as (...args: unknown[]) => unknown)) {
          if (part.length >= 12 && !germanParts.includes(part)) parts.add(part);
        }
      }
    }
  }
  return { whole, parts };
}

/** No element on the page says one of the wizard's English texts — as its
 * own text, or as its label, title or placeholder. */
function expectNoEnglish() {
  const english = englishOnlyTexts();
  const shown: string[] = [];
  for (const element of document.body.querySelectorAll("*")) {
    const own = [...element.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent ?? "")
      .join("")
      .trim();
    shown.push(own);
    for (const name of ["aria-label", "title", "placeholder"]) {
      shown.push(element.getAttribute(name) ?? "");
    }
  }
  expect(shown.filter((text) => english.whole.has(text))).toEqual([]);
  const parts = [...english.parts];
  expect(shown.filter((text) => parts.some((part) => text.includes(part)))).toEqual([]);
}

describe("first-run setup in the browser's language (issue 704)", () => {
  afterEach(() => {
    delete (navigator as { languages?: unknown }).languages;
    delete (window as { isSecureContext?: boolean }).isSecureContext;
    delete (document as { execCommand?: unknown }).execCommand;
    vi.unstubAllGlobals();
  });

  it("speaks German to a German browser, step after step", async () => {
    prefer(["de-DE", "de", "en-US", "en"]);
    const hub = fakeHub(freshStatus());
    const first = renderWizard();

    expect(
      await screen.findByRole("heading", { name: "Wie willst du palaia nutzen?" }),
    ).toBeInTheDocument();
    expect(document.title).toBe("Einrichten · palaia");
    expect(document.documentElement.lang).toBe("de");
    expect(screen.getByText("Schritt 1 von 6")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /mit chatgpt und claude/i })).toBeInTheDocument();
    expect(screen.getByText("Empfohlen")).toBeInTheDocument();
    expectNoEnglish();

    fireEvent.click(screen.getByRole("button", { name: /^weiter$/i }));
    expect(
      await screen.findByRole("heading", { name: "Leg dein erstes Gedächtnis an" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("list", { name: "Schritte" })).getByRole("button", {
        name: "Wie du palaia nutzt (erledigt)",
      }),
    ).toBeInTheDocument();
    expectNoEnglish();

    fireEvent.click(screen.getByRole("button", { name: /gedächtnis anlegen/i }));
    expect(await screen.findByRole("heading", { name: "Leg dein Konto an" })).toBeInTheDocument();
    expectNoEnglish();
    fireEvent.change(screen.getByLabelText("Benutzername"), { target: { value: "owner" } });
    fireEvent.change(screen.getByLabelText("Passwort"), { target: { value: "a-long-passphrase" } });
    fireEvent.change(screen.getByLabelText("Passwort wiederholen"), {
      target: { value: "a-long-passphrase" },
    });
    fireEvent.click(screen.getByRole("button", { name: /konto anlegen/i }));

    expect(
      await screen.findByRole("heading", {
        name: "Starte palaia neu, um die Anmeldung einzuschalten",
      }),
    ).toBeInTheDocument();
    expectNoEnglish();
    first.unmount();
    hub.state.status = {
      ...hub.state.status,
      sign_in_active: true,
      dashboard_sign_in: true,
      restart_required: false,
    };
    renderWizard();
    expect(
      await screen.findByRole("heading", { name: "Cloud-Zugang einschalten" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/öffentliche adresse/i)).toHaveValue(PUBLIC);
    expectNoEnglish();
    fireEvent.click(screen.getByRole("button", { name: /cloud-zugang einschalten/i }));
    expect(
      await screen.findByRole("heading", {
        name: "Starte palaia neu, um den Cloud-Zugang einzuschalten",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "palaia neu starten" })).toBeInTheDocument();
    expectNoEnglish();
    expect(hub.calls.some((c) => c.path === "/api/auth/owner")).toBe(true);
  });

  it("speaks German on the connect and done steps too", async () => {
    prefer(["de"]);
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();

    expect(await screen.findByRole("heading", { name: "Verbinde deine KI-App" })).toBeInTheDocument();
    expect(screen.getByText("Warte auf die erste Anfrage deiner KI-App…")).toBeInTheDocument();
    expectNoEnglish();
    fireEvent.click(screen.getByRole("button", { name: /erst einmal überspringen/i }));
    expect(await screen.findByRole("heading", { name: "Alles eingerichtet" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /palaia öffnen/i })).toBeInTheDocument();
    expectNoEnglish();
  });

  // Issue 745: someone who set palaia up without an assistant learns at the
  // end how to bring an existing memory in — the sentence the install skill
  // gives, which any connected AI app answers with the migration guide.
  it.each([
    {
      languages: ["en-US", "en"],
      title: "You're set up",
      hint:
        "Have notes or an AI memory somewhere else? Any time, tell an AI app connected to " +
        "palaia “bring my old memory into palaia”. Nothing in the old tool is changed.",
    },
    {
      languages: ["de-DE", "de"],
      title: "Alles eingerichtet",
      hint:
        "Notizen oder ein KI-Gedächtnis woanders? Sag jederzeit einer mit palaia verbundenen " +
        "KI-App „Hol mein altes Gedächtnis nach palaia“. Im alten Tool ändert sich nichts.",
    },
  ])("ends by saying how to bring an old memory in ($title)", async ({ languages, title, hint }) => {
    prefer(languages);
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        sign_in_active: true,
        configured_sign_in: true,
        client_connected: true,
      }),
    );
    renderWizard();

    const heading = await screen.findByRole("heading", { name: title });
    const panel = within(heading.closest("section")!);
    expect(panel.getByText(hint)).toBeInTheDocument();
    if (languages[0] === "de-DE") expectNoEnglish();
  });

  it("says in German how long ago the key was used, with one period", async () => {
    // German `timeAgo` ends in an abbreviation ("vor 2 Min."): the status
    // line must not add a second period after it.
    prefer(["de"]);
    const hub = fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    hub.state.tokens = [
      {
        id: "tok_used",
        name: "Claude Code CLI",
        profile: "default",
        scopes: [],
        created_at: "2026-11-29T09:00:00Z",
        revoked_at: null,
        last_used_at: new Date(Date.now() - 120_000).toISOString(),
      },
    ];
    renderWizard("/onboarding?step=connect");
    await screen.findByRole("heading", { name: "Verbinde deine KI-App" });
    fireEvent.click(screen.getByRole("radio", { name: /^Claude Code CLI/ }));
    const line = await screen.findByText(/^Letzte Anfrage vor 2 Min/);
    expect(line.textContent).toBe("Letzte Anfrage vor 2 Min.");
  });

  it("speaks German for every app on the private network, through creating its key", async () => {
    prefer(["de-DE", "de"]);
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();
    await screen.findByRole("heading", { name: "Verbinde deine KI-App" });
    const cards = () => screen.getAllByRole("radio");
    const names = cards().map((card) => card.textContent ?? "");
    expect(names).toContain(
      "Eine andere KI-Appein paar Minuten" +
        "Für jede App, die einen Server über seine Adresse hinzufügen kann.",
    );
    expect(names).toContain("Claude Code CLIeinmal einfügen · 1 Min.Für Claude Code im Terminal.");
    expect(names.some((name) => name.startsWith("ChatGPT Desktop / Codex"))).toBe(true);

    for (const name of names) {
      fireEvent.click(cards().find((card) => card.textContent === name)!);
      await waitFor(() => expect(cards().find((c) => c.textContent === name)).toBeChecked());
      expectNoEnglish();
      const create = screen.queryByRole("button", { name: "Zugangsschlüssel erstellen" });
      if (!create) continue;
      await screen.findByText(/^Gedächtnis$/); // the tool set's memories have loaded
      expectNoEnglish();
      fireEvent.click(create);
      await screen.findByText(/^Warte auf .* …$/);
      expectNoEnglish();
      for (const tab of screen.queryAllByRole("tab")) {
        fireEvent.click(tab);
        expectNoEnglish();
      }
    }
  });

  it("gives a German app its prompt and its desktop steps in German", async () => {
    prefer(["de"]);
    fakeHub(
      freshStatus({
        goal: "private",
        vaults: ["work"],
        profiles: ["default"],
        skipped: ["account"],
      }),
    );
    renderWizard();
    await screen.findByRole("heading", { name: "Verbinde deine KI-App" });

    fireEvent.click(screen.getByRole("radio", { name: /^Claude Code CLI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Zugangsschlüssel erstellen" }));
    fireEvent.click(await screen.findByText("Weitere Optionen", { selector: "summary" }));
    const prompt =
      screen.getByText(/^Bitte verbinde Claude Code für alle meine Ordner/).textContent ?? "";
    expect(prompt).toContain(`--scope user palaia ${window.location.origin}/mcp/default/`);
    expect(prompt).toContain('"Authorization: Bearer plt_test_key"');

    fireEvent.click(screen.getByRole("radio", { name: /^ChatGPT Desktop \/ Codex/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Zugangsschlüssel erstellen" }));
    expect(
      await screen.findByText(/^Wähl unter Headers den Punkt Add header/),
    ).toBeInTheDocument();
    expect(screen.getByText(/^Speichere in palaia eine Testnotiz/)).toBeInTheDocument();
  });

  it("without cloud access starts with an app that works without it, and waits for no other (issue 1399)", async () => {
    fakeHub(
      freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"], skipped: ["cloud"] }),
    );
    renderWizard("/onboarding?step=connect");
    await screen.findByRole("heading", { name: /connect your ai app/i });

    const picked = () => screen.getAllByRole("radio").find((r) => r.getAttribute("aria-checked") === "true")!;
    expect(picked()).not.toHaveTextContent(/needs cloud access/i);
    const claude = screen.getAllByRole("radio").find((r) => /needs cloud access/i.test(r.textContent ?? ""))!;
    fireEvent.click(claude);
    expect(picked()).toBe(claude);
    expect(screen.queryByText(/waiting for the first request/i)).not.toBeInTheDocument();
  });

  it("speaks German for the cloud apps, before and after cloud access works", async () => {
    prefer(["de"]);
    fakeHub(freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }));
    // Before: the step says what is missing, and offers ChatGPT on the desktop.
    const first = renderWizard("/onboarding?step=connect");
    await screen.findByRole("heading", { name: "Verbinde deine KI-App" });
    fireEvent.click(screen.getAllByRole("radio").find((r) => /^Claude(?! )/.test(r.textContent ?? ""))!);
    expect(screen.getByRole("button", { name: "Cloud-Zugang einschalten" })).toBeInTheDocument();
    // Issue 734: each card says when it is the one, in German.
    expect(
      screen.getAllByRole("radio").find((r) => /^Claude Desktop/.test(r.textContent ?? "")),
    ).toHaveTextContent("Für Claude Desktop ohne Cloud-Zugang.");
    expectNoEnglish();
    fireEvent.click(screen.getAllByRole("radio").find((r) => /^ChatGPT(?! Desktop)/.test(r.textContent ?? ""))!);
    expect(await screen.findByText(/^Verbinde ChatGPT auf deinem Computer direkt/)).toBeInTheDocument();
    expect(screen.getByText(/^Damit ChatGPT im Browser Notizen speichern kann/)).toBeInTheDocument();
    expectNoEnglish();
    first.unmount();

    // After: the address to add, and the steps in the app.
    fakeHub(
      freshStatus({
        goal: "cloud",
        vaults: ["work"],
        profiles: ["default"],
        owner_configured: true,
        mode: "cloud",
        sign_in_active: true,
        issuer: PUBLIC,
        cloud_ready: true,
        cloud_verified: true,
      }),
    );
    renderWizard("/onboarding?step=connect");
    await screen.findByRole("heading", { name: "Verbinde deine KI-App" });
    // Claude's own menu in German (issue 714).
    expect(screen.getByText(/Anpassen → Connectors\./)).toBeInTheDocument();
    // Issue 734: Claude covers Claude Desktop, and the address names a tool set.
    const cards = screen.getAllByRole("radio").map((r) => r.textContent ?? "");
    expect(cards[0]).toContain("Für Claude im Browser, in Claude Desktop und auf dem Handy.");
    expect(cards.find((c) => c.startsWith("Claude Desktop"))).toContain(
      "Nur ohne Cloud-Zugang nötig.",
    );
    expect(
      screen.getByText(
        "„default“ in der Adresse ist palaias Standard-Tool-Set, kein Gedächtnis. Es enthält " +
          "alle deine Gedächtnisse, solange du das nicht unter Einstellungen › Erweitert änderst.",
      ),
    ).toBeInTheDocument();
    expectNoEnglish();
    fireEvent.click(screen.getAllByRole("radio").find((r) => /^ChatGPT(?! Desktop)/.test(r.textContent ?? ""))!);
    expect(await screen.findByText(/^Damit ChatGPT im Browser Notizen speichern kann/)).toBeInTheDocument();
    expect(screen.getByText(/^Öffne auf chatgpt\.com/)).toBeInTheDocument();
    expectNoEnglish();
  });

  it("says in German what each check of the cloud address found (issue 734)", async () => {
    prefer(["de"]);
    const status = freshStatus({
      goal: "cloud",
      vaults: ["standard"],
      profiles: ["default"],
      owner_configured: true,
      mode: "cloud",
      configured_mode: "cloud",
      sign_in_active: true,
      configured_sign_in: true,
      issuer: PUBLIC,
      configured_issuer: PUBLIC,
      public_url: PUBLIC,
      cloud_ready: true,
    });
    // Everything passes.
    fakeHub(status);
    const passing = renderWizard();
    expect(
      await screen.findByRole("heading", { name: "Der Cloud-Zugang funktioniert" }),
    ).toBeInTheDocument();
    expect(screen.getByText(`Anmeldedaten für ${PUBLIC} gefunden.`)).toBeInTheDocument();
    expect(
      screen.getByText("Die KI-Verbindung antwortet und verlangt eine Anmeldung."),
    ).toBeInTheDocument();
    expect(screen.getByText("Die Verwaltung bleibt privat.")).toBeInTheDocument();
    expect(screen.getByText("Das Dashboard bleibt privat.")).toBeInTheDocument();
    expect(screen.queryByText(/sign-in details found|stays private\./i)).not.toBeInTheDocument();
    expectNoEnglish();
    passing.unmount();

    // Two checks fail: one side did not answer, the other redirected.
    const hub = fakeHub(status);
    hub.state.selfTest = {
      checked_url: PUBLIC,
      reachable: false,
      status_code: 200,
      latency_ms: 80,
      error: `could not confirm that the admin API stays private: nothing answered at ${PUBLIC}/api/info within 8s.`,
      error_code: "no_answer",
      error_params: { url: `${PUBLIC}/api/info`, seconds: "8" },
      checks: [
        {
          id: "discovery",
          passed: true,
          detail: `sign-in details found for ${PUBLIC}.`,
          code: "signin_found",
          params: { issuer: PUBLIC },
        },
        {
          id: "admin_private",
          passed: false,
          detail: `could not confirm that the admin API stays private: nothing answered at ${PUBLIC}/api/info within 8s.`,
          code: "no_answer",
          params: { url: `${PUBLIC}/api/info`, seconds: "8" },
        },
        {
          id: "dashboard_private",
          passed: false,
          detail:
            `${PUBLIC}/ answered HTTP 302, a redirect to https://login.example.com/ instead of ` +
            "refusing, so palaia cannot confirm that the dashboard stays private.",
          code: "not_refused_redirect",
          params: { url: `${PUBLIC}/`, status: "302", location: "https://login.example.com/" },
        },
      ],
    };
    renderWizard();
    expect(
      await screen.findByText(
        "palaia kann nicht bestätigen, dass die Verwaltung privat bleibt: Unter " +
          `${PUBLIC}/api/info hat innerhalb von 8 Sekunden nichts geantwortet.`,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        `${PUBLIC}/ hat mit HTTP 302 (eine Weiterleitung auf https://login.example.com/) ` +
          "geantwortet, statt abzulehnen. palaia kann also nicht bestätigen, dass das Dashboard " +
          "privat bleibt. Richte den Tunnel auf palaias Cloud-Eingang (Port 8422 auf dem " +
          "Server). Der lehnt das ab.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/could not confirm|answered HTTP/i)).not.toBeInTheDocument();
    expectNoEnglish();
  });

  it("speaks English to a browser whose languages it does not speak", async () => {
    prefer(["ja-JP", "ja", "pt"]);
    fakeHub(freshStatus());
    renderWizard();
    expect(
      await screen.findByRole("heading", { name: /how do you want to use palaia/i }),
    ).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
  });

  it("marks the account form so password managers see a sign-up", async () => {
    fakeHub(freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }));
    renderWizard();
    await screen.findByRole("heading", { name: /create your account/i });

    const username = screen.getByLabelText(/^username/i);
    const password = screen.getByLabelText(/^password/i);
    const repeat = screen.getByLabelText(/repeat the password/i);
    expect(username).toHaveAttribute("autocomplete", "username");
    expect(username).toHaveAttribute("name", "username");
    for (const field of [password, repeat]) {
      expect(field).toHaveAttribute("type", "password");
      expect(field).toHaveAttribute("autocomplete", "new-password");
    }
    // One form holds all three, as a sign-up form does.
    const form = username.closest("form");
    expect(form).not.toBeNull();
    expect(form).toContainElement(password);
    expect(form).toContainElement(repeat);
  });

  it("suggests a strong password, puts it into both fields and shows it", async () => {
    const hub = fakeHub(freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }));
    renderWizard();
    await screen.findByRole("heading", { name: /create your account/i });
    const password = screen.getByLabelText(/^password/i);
    const repeat = screen.getByLabelText(/repeat the password/i);

    fireEvent.click(screen.getByRole("button", { name: "Suggest a password" }));
    const shown = screen.getByTestId("suggested-password").textContent ?? "";
    expect(shown).toMatch(/^[A-Za-z2-9]{5}(-[A-Za-z2-9]{5}){3}$/);
    expect(password).toHaveValue(shown);
    expect(repeat).toHaveValue(shown);

    fireEvent.click(screen.getByRole("button", { name: "Suggest another" }));
    const next = screen.getByTestId("suggested-password").textContent ?? "";
    expect(next).not.toBe(shown);
    expect(password).toHaveValue(next);

    // Typed over, it is no longer the suggestion: it is not shown any more.
    fireEvent.change(password, { target: { value: "my own passphrase" } });
    expect(screen.queryByTestId("suggested-password")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Suggest a password" }));
    const used = screen.getByTestId("suggested-password").textContent ?? "";

    fireEvent.change(screen.getByLabelText(/^username/i), { target: { value: "owner" } });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));
    await screen.findByRole("heading", { name: /restart palaia to turn on sign-in/i });
    expect(hub.calls.find((c) => c.path === "/api/auth/owner")?.body).toEqual({
      username: "owner",
      password: used,
    });
  });

  it("copies the suggested password on the plain-HTTP dashboard", async () => {
    // The tailnet dashboard: no secure context, so no navigator.clipboard.
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    expect(navigator.clipboard).toBeUndefined();
    let copied = "";
    const execCommand = vi.fn((command: string) => {
      const area = document.activeElement as HTMLTextAreaElement;
      copied = area.value.slice(area.selectionStart, area.selectionEnd);
      return command === "copy";
    });
    Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
    fakeHub(freshStatus({ goal: "cloud", vaults: ["work"], profiles: ["default"] }));
    renderWizard();
    await screen.findByRole("heading", { name: /create your account/i });

    fireEvent.click(screen.getByRole("button", { name: "Suggest a password" }));
    const shown = screen.getByTestId("suggested-password").textContent ?? "";
    fireEvent.click(screen.getByRole("button", { name: /^copy$/i }));

    expect(await screen.findByText("Password copied.")).toBeInTheDocument();
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(copied).toBe(shown);
  });
});

/** Text a person would read that is written into a component file itself:
 * JSX text, a string in a JSX child expression, or a string given to a
 * prop that is shown (title, label, …). Read with TypeScript's own parser. */
function ownTexts(file: string, source: string): string[] {
  const shownProps = new Set([
    "title",
    "label",
    "description",
    "placeholder",
    "aria-label",
    "hint",
    "summary",
    "confirmLabel",
  ]);
  const words = /[A-Za-z]{2,}/;
  const names = new Set(["palaia"]); // the product's name reads the same everywhere
  // A string that is rendered, not compared: `{"Hi"}`, `{a ? "Hi" : b}`, `{a ?? "Hi"}`.
  const isShown = (node: ts.Node): boolean => {
    const parent = node.parent;
    if (ts.isJsxExpression(parent) || ts.isParenthesizedExpression(parent)) return true;
    if (ts.isConditionalExpression(parent)) {
      return (node === parent.whenTrue || node === parent.whenFalse) && isShown(parent);
    }
    if (ts.isBinaryExpression(parent)) {
      const op = parent.operatorToken.kind;
      const fallback =
        op === ts.SyntaxKind.QuestionQuestionToken ||
        op === ts.SyntaxKind.BarBarToken ||
        op === ts.SyntaxKind.AmpersandAmpersandToken;
      return fallback && node === parent.right && isShown(parent);
    }
    return false;
  };
  const found: string[] = [];
  const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const visit = (node: ts.Node, inJsxChild: boolean) => {
    if (ts.isJsxText(node)) {
      const text = node.getText(sf).trim();
      // Code (an address, a command) reads the same in every language.
      const inCode =
        ts.isJsxElement(node.parent) && node.parent.openingElement.tagName.getText(sf) === "code";
      if (words.test(text) && !inCode && !names.has(text)) found.push(text.replace(/\s+/g, " "));
    } else if (ts.isJsxAttribute(node)) {
      const name = node.name.getText(sf);
      const value = node.initializer;
      if (value && ts.isStringLiteral(value) && shownProps.has(name) && words.test(value.text)) {
        found.push(`${name}="${value.text}"`);
      }
      return; // other attributes (className, href, …) are not read
    } else if (
      inJsxChild &&
      (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
      words.test(node.text) &&
      isShown(node)
    ) {
      found.push(node.getText(sf));
    }
    const child =
      ts.isJsxExpression(node) && node.parent && !ts.isJsxAttribute(node.parent)
        ? true
        : ts.isJsxElement(node) || ts.isJsxFragment(node) || ts.isJsxSelfClosingElement(node)
          ? false
          : inJsxChild;
    ts.forEachChild(node, (next) => visit(next, child));
  };
  visit(sf, false);
  return found;
}

/** Issue 704: every text the wizard shows comes from a catalog. A plain
 * English string typed into one of its files (as JSX text or a label
 * attribute) would show up untranslated, so this fails on one. */
describe("the wizard's source", () => {
  const sources = import.meta.glob<string>(
    [
      "./Onboarding.tsx",
      "./CloudStep.tsx",
      "./ConnectStep.tsx",
      "./RestartByHand.tsx",
      "../../components/{Stepper,RestartHub,Dialog,Field,AddToClaudeButton,ConnectPanel}.tsx",
    ],
    { query: "?raw", import: "default", eager: true },
  );

  it("reads every file it checks", () => {
    expect(Object.keys(sources)).toHaveLength(10);
  });

  it.each(Object.entries(sources))("%s has no text of its own", (file, source) => {
    expect(ownTexts(file, source)).toEqual([]);
  });

  it("would catch one", () => {
    const sample = `export const A = () => (
      <Panel title="Create your account" className="x" aria-label={t.ok}>
        Hello there {busy ? "Preparing…" : t.done} {t.fine} <code>.ts.net</code>
        {kind === "notYet" ? t.a : t.b}
      </Panel>
    );`;
    expect(ownTexts("sample.tsx", sample)).toEqual([
      'title="Create your account"',
      "Hello there",
      '"Preparing…"',
    ]);
  });
});
