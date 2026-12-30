/**
 * "Set up tidying" (issue 1221): the way from "palaia does not tidy up" to a
 * working setup for an install whose first-run setup is long finished —
 * the model, when to tidy up each memory nobody answered for, and what
 * happens now.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type {
  AiToolsView,
  ConsolidationSettings,
  ConsolidationStatus,
  ModelView,
  SetupStatus,
  VaultSummary,
} from "../../lib/api/client";
import { TidyUp } from "./TidyUp";

function setUp(overrides: Partial<SetupStatus> = {}): SetupStatus {
  return {
    completed: true,
    goal: "private",
    skipped: [],
    owner_configured: true,
    vaults: ["work", "shared"],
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
    first_memory_saved: true,
    problems: [],
    problem_pages: {},
    // "shared" is read-only: it must not be asked about.
    consolidation_unanswered: ["work", "shared"],
    ...overrides,
  };
}

const NO_MODEL: ModelView = {
  choice: "none",
  tool: null,
  api: null,
  providers: [],
  usage: null,
  runner_override: false,
  curator_active: false,
};

const CODEX_READY: AiToolsView = {
  available: true,
  reason: null,
  helper: { version: "1", user: "pi", arch: "x86_64", glibc: "2.36", mem_mb: 8192 },
  tools: [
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

const VAULTS: VaultSummary[] = [
  { key: "work", purpose: "Work notes.", path: "/x", writable: true, note_count: 3 },
  { key: "shared", purpose: "Team notes.", path: "/y", writable: false, note_count: 9 },
];

const UNSET: ConsolidationSettings = {
  mode: "unset",
  after_import: false,
  schedule: { kind: "off", time: "03:00", weekday: null },
  include_human_notes: false,
  max_changes_per_run: 50,
  runner: null,
};

function tidying(vault: string, settings: ConsolidationSettings, modelActive: boolean): ConsolidationStatus {
  return {
    vault,
    settings,
    answered: settings.mode !== "unset",
    running: false,
    model_active: modelActive,
    model_label: modelActive ? "Codex (AI tool on the palaia server)" : "No model chosen",
    runner_options: [{ value: null, label: "The model from Settings > Model" }],
    paused: null,
    last_run: null,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function fakeHub(status: SetupStatus, model: ModelView, options: { statusFailsAfterModel?: boolean } = {}) {
  const state = { status, model, settings: { ...UNSET }, statusFails: false };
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
      const active = state.model.choice !== "none";
      switch (`${method} ${url.pathname}`) {
        case "GET /api/setup":
          return state.statusFails ? json({ detail: "palaia is restarting" }, 503) : json(state.status);
        case "PUT /api/setup":
          state.status = { ...state.status, ...body };
          return json(state.status);
        case "GET /api/model":
          return json(state.model);
        case "PUT /api/model":
          state.model = { ...state.model, choice: body.choice, tool: body.tool ?? null };
          state.statusFails = Boolean(options.statusFailsAfterModel);
          return json(state.model);
        case "GET /api/ai-tools":
        case "POST /api/ai-tools/refresh":
          return json(CODEX_READY);
        case "GET /api/vaults":
          return json(VAULTS);
        case "GET /api/vaults/work/consolidation":
          return json(tidying("work", state.settings, active));
        case "PUT /api/vaults/work/consolidation":
          state.settings = body;
          state.status = {
            ...state.status,
            consolidation_unanswered: (state.status.consolidation_unanswered ?? []).filter((v) => v !== "work"),
          };
          return json(tidying("work", state.settings, active));
        default:
          return json({ detail: "not in this fake" }, 404);
      }
    }),
  );
  return { state, calls };
}

function renderPage(at = "/tidy-up") {
  const router = createMemoryRouter(
    [
      { path: "/tidy-up", element: <TidyUp /> },
      { path: "/", element: <h1>Overview</h1> },
    ],
    { initialEntries: [at] },
  );
  return render(
    <ToastProvider>
      <RouterProvider router={router} />
    </ToastProvider>,
  );
}

function rail() {
  return within(screen.getByRole("list", { name: /^steps$/i }));
}

describe("Set up tidying (issue 1221)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("goes from no model to a model, when to tidy up, and a summary of what happens now", async () => {
    const hub = fakeHub(setUp(), NO_MODEL);
    renderPage();

    expect(await screen.findByRole("heading", { name: "Tidy up your memories?" })).toBeInTheDocument();
    expect(rail().getByRole("button", { name: /AI model/ })).toBeInTheDocument();
    // Not skipped while the model step is still open (issue #1240).
    expect(rail().getByText("When to tidy up").closest("li")).toHaveClass("stepper__step--todo");
    fireEvent.click(await screen.findByRole("radio", { name: /^Codex/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    // Only the memory palaia can write to is asked about.
    expect(await screen.findByRole("heading", { name: "Should palaia tidy up “work”?" })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("radio", { name: /Suggest changes for me to approve/ }));
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));

    expect(await screen.findByRole("heading", { name: "palaia tidies up now" })).toBeInTheDocument();
    const summary = await screen.findByTestId("tidy-up-summary");
    expect(summary).toHaveTextContent("palaia files new notes from the inbox with Codex from now on.");
    expect(await within(summary).findByText(/palaia suggests changes you approve, after every import/)).toBeInTheDocument();
    expect(summary).not.toHaveTextContent("shared");
    expect(summary).toHaveTextContent("Suggestions wait for you under Memories › Needs review.");
    expect(screen.getByRole("link", { name: "To the Overview" })).toHaveAttribute("href", "/");

    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/model", body: { choice: "tool", tool: "codex" } });
    expect(hub.calls.some((c) => c.path === "/api/vaults/shared/consolidation")).toBe(false);
  });

  it("takes 'No model' as the answer, records it, and says palaia doesn't tidy up", async () => {
    const hub = fakeHub(setUp(), NO_MODEL);
    renderPage();

    fireEvent.click(await screen.findByRole("radio", { name: /No model/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "palaia doesn't tidy up" })).toBeInTheDocument();
    expect(rail().getByText("When to tidy up").closest("li")).toHaveClass("stepper__step--skipped");
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/setup", body: { skipped: ["model"] } });
    // Without a model nobody is asked when to tidy up.
    expect(hub.calls.some((c) => c.method === "PUT" && c.path.endsWith("/consolidation"))).toBe(false);
  });

  it("shows 'When to tidy up' as still to come, not done, before a model is chosen on a fresh server", async () => {
    fakeHub(setUp({ consolidation_unanswered: [] }), NO_MODEL);
    renderPage();
    expect(await screen.findByRole("heading", { name: "Tidy up your memories?" })).toBeInTheDocument();
    expect(rail().getByText("When to tidy up").closest("li")).toHaveClass("stepper__step--todo");
  });

  it("opens on 'when' for the Overview's link once a model works", async () => {
    fakeHub(setUp(), { ...NO_MODEL, choice: "tool", tool: "codex" });
    renderPage("/tidy-up?step=when");

    expect(await screen.findByRole("heading", { name: "Should palaia tidy up “work”?" })).toBeInTheDocument();
  });

  it("opens on the model for the Overview's 'Fix', even when memories are open", async () => {
    fakeHub(setUp(), { ...NO_MODEL, choice: "tool", tool: "codex" });
    renderPage("/tidy-up?step=model");

    expect(await screen.findByRole("heading", { name: "Tidy up your memories?" })).toBeInTheDocument();
  });

  it("moves on once the model is saved, even when the setup status does not come (issue 1225)", async () => {
    fakeHub(setUp(), NO_MODEL, { statusFailsAfterModel: true });
    renderPage();

    fireEvent.click(await screen.findByRole("radio", { name: /^Codex/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    // The status known before still lists "work" as open: it is asked next.
    expect(await screen.findByRole("heading", { name: "Should palaia tidy up “work”?" })).toBeInTheDocument();
    expect(screen.queryByText(/palaia is restarting/)).toBeNull();
  });

  it("does not say palaia tidies up while the saved API key is at its monthly limit (issue 1225)", async () => {
    const atLimit: ModelView = {
      ...NO_MODEL,
      choice: "api",
      api: {
        provider: "anthropic",
        model: "claude-haiku-4-5",
        base_url: null,
        monthly_limit_usd: 5,
        price_input_per_mtok: null,
        price_output_per_mtok: null,
        has_key: true,
      } as ModelView["api"],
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
      usage: { month: "2026-12", cost_usd: 5, input_tokens: 1, output_tokens: 1, runs: 3, limit_reached: true },
      curator_active: true,
    };
    fakeHub(setUp({ consolidation_unanswered: [] }), atLimit);
    renderPage("/tidy-up?step=model");

    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "palaia can't tidy up yet" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "palaia tidies up now" })).toBeNull();
    expect(await screen.findByTestId("tidy-up-summary")).toHaveTextContent(
      "The API key is at its monthly limit",
    );
  });

  it("can be left for later, back to the Overview", async () => {
    fakeHub(setUp(), NO_MODEL);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Later" }));
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
  });
});
