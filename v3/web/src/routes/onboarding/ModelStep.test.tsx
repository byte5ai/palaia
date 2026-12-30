/**
 * The setup's model step (SPEC-701 "Choosing", SPEC-702 "The user
 * decides"): asked once the rest is set up, answered with a tool, an API
 * key or "No model", and never a dead end on a palaia without AI tools on
 * its server.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type { AiToolsView, ModelView, SetupStatus } from "../../lib/api/client";
import { Onboarding } from "./Onboarding";

function setUp(overrides: Partial<SetupStatus> = {}): SetupStatus {
  return {
    completed: false,
    goal: "private",
    skipped: [],
    owner_configured: true,
    vaults: ["work"],
    profiles: ["default"],
    mode: "locked",
    sign_in_active: true,
    issuer: null,
    configured_mode: "locked",
    configured_sign_in: true,
    configured_issuer: null,
    dashboard_sign_in: false,
    configured_dashboard_sign_in: false,
    public_url: null,
    cloud_url_hint: null,
    restart_required: false,
    restart_supported: true,
    cloud_ready: false,
    cloud_verified: false,
    client_connected: true,
    first_memory_saved: false,
    problems: [],
    problem_pages: {},
    ...overrides,
  };
}

const MODEL: ModelView = {
  choice: "none",
  tool: null,
  api: null,
  providers: [
    {
      id: "anthropic",
      label: "Anthropic",
      default_model: "claude-haiku-4-5",
      needs_base_url: false,
      key_secret: "model-api-key-anthropic",
      default_price_input_per_mtok: 1,
      default_price_output_per_mtok: 5,
    },
  ],
  usage: { month: "2026-12", cost_usd: 0, input_tokens: 0, output_tokens: 0, runs: 0, limit_reached: false },
  runner_override: false,
  curator_active: false,
};

const NO_HELPER: AiToolsView = { available: false, reason: "no helper", helper: null, tools: [] };

const WITH_TOOLS: AiToolsView = {
  available: true,
  reason: null,
  helper: { version: "1", user: "pi", arch: "x86_64", glibc: "2.36", mem_mb: 8192 },
  tools: [
    {
      tool: "claude",
      label: "Claude Code",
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
    },
    {
      tool: "codex",
      label: "Codex",
      state: "signed_in",
      found: true,
      path: "/home/pi/.local/bin/codex",
      version: "0.171.0",
      signed_in: true,
      plan: "Pro",
      confinement: "passed",
      confinement_reason: null,
      can_sign_out: true,
      sign_in_hint: null,
      ram_warning: false,
      route_error: null,
      route_enforced: null,
      route_enforcement_reason: null,
    },
  ],
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function fakeHub(status: SetupStatus, model: ModelView | null, tools: AiToolsView) {
  const state = { status, model, tools };
  const calls: Call[] = [];
  const json = (body: unknown, code = 200) =>
    Promise.resolve(
      new Response(JSON.stringify(body), { status: code, headers: { "content-type": "application/json" } }),
    );
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://100.64.0.1:8420");
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path: url.pathname, body });
      switch (`${method} ${url.pathname}`) {
        case "GET /api/setup":
          return json(state.status);
        case "PUT /api/setup":
          state.status = { ...state.status, ...body };
          return json(state.status);
        case "GET /api/model":
          return state.model ? json(state.model) : json({ detail: "Not Found" }, 404);
        case "PUT /api/model":
          state.model = { ...state.model!, choice: body.choice, tool: body.tool ?? null };
          return json(state.model);
        case "GET /api/ai-tools":
        case "POST /api/ai-tools/refresh":
          return json(state.tools);
        default:
          return json({ detail: "not in this fake" }, 404);
      }
    }),
  );
  return { state, calls };
}

function renderWizard() {
  return render(
    <MemoryRouter initialEntries={["/onboarding"]}>
      <ToastProvider>
        <Onboarding />
      </ToastProvider>
    </MemoryRouter>,
  );
}

function rail() {
  return within(screen.getByRole("list", { name: /^steps$/i }));
}

describe("first-run setup: the model step", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("asks once the rest is set up, and takes No model as an answer without AI tools on the server", async () => {
    const hub = fakeHub(setUp(), MODEL, NO_HELPER);
    renderWizard();

    expect(await screen.findByRole("heading", { name: "Tidy up your memories?" })).toBeInTheDocument();
    expect(rail().getByRole("button", { name: /Tidying up/ })).toBeInTheDocument();
    expect(await screen.findByText(/can't use AI tools on its server/)).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Continue" });
    // Nothing is chosen for the person: the step needs an answer, and
    // Continue says so instead of being a dead button (issue #1240).
    expect(go).toBeEnabled();
    fireEvent.click(go);
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose one of the options.");
    expect(hub.calls.some((c) => c.method === "PUT" && c.path === "/api/model")).toBe(false);

    fireEvent.click(screen.getByRole("radio", { name: /No model/ }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(go);

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/model", body: { choice: "none" } });
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/setup", body: { skipped: ["model"] } });
  });

  it("offers a ready AI tool with its plan and the usage-limit note, and saves it", async () => {
    const hub = fakeHub(setUp(), MODEL, WITH_TOOLS);
    renderWizard();

    const codex = await screen.findByRole("radio", { name: /^Codex/ });
    expect(codex).toHaveTextContent("Plan: Pro");
    expect(codex).not.toHaveTextContent("Signed in");
    expect(screen.getByText(/same usage limits as your own use of the tool/)).toBeInTheDocument();
    fireEvent.click(codex);
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/model", body: { choice: "tool", tool: "codex" } });
    expect(hub.calls.some((c) => c.method === "PUT" && c.path === "/api/setup")).toBe(false);
  });

  it("opens the AI tools from the step to install or sign in", async () => {
    fakeHub(setUp(), MODEL, WITH_TOOLS);
    renderWizard();
    const open = await screen.findByRole("button", { name: "Install or sign in" });
    expect(screen.queryByTestId("ai-tool-claude")).not.toBeInTheDocument();
    fireEvent.click(open);
    const claude = within(await screen.findByTestId("ai-tool-claude"));
    expect(claude.getByRole("button", { name: "Install" })).toBeInTheDocument();
  });

  it("is not asked again once answered with No model", async () => {
    fakeHub(setUp({ skipped: ["model"] }), MODEL, NO_HELPER);
    renderWizard();
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
  });

  it("is left out on a palaia without model access", async () => {
    fakeHub(setUp(), null, NO_HELPER);
    renderWizard();
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    await waitFor(() => expect(rail().queryByRole("button", { name: /Tidying up/ })).not.toBeInTheDocument());
  });
});
