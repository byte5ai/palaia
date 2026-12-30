/**
 * The setup's tidy-up step (SPEC-702 "The user decides"): asked once the
 * rest is set up, impossible to skip, and the setup cannot be finished
 * while a memory's answer is open.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type {
  ConsolidationSettings,
  ConsolidationStatus,
  ModelView,
  SetupStatus,
} from "../../lib/api/client";
import { Onboarding } from "./Onboarding";
import { stepViews } from "./steps";

function setUp(overrides: Partial<SetupStatus> = {}): SetupStatus {
  return {
    completed: false,
    goal: "private",
    skipped: ["model"],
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
    consolidation_unanswered: ["work"],
    ...overrides,
  };
}

const MODEL: ModelView = {
  choice: "none",
  tool: null,
  api: null,
  providers: [],
  usage: null,
  runner_override: false,
  curator_active: false,
};

const UNSET: ConsolidationSettings = {
  mode: "unset",
  after_import: false,
  schedule: { kind: "off", time: "03:00", weekday: null },
  include_human_notes: false,
  max_changes_per_run: 50,
  runner: null,
};

function tidying(settings: ConsolidationSettings, modelActive: boolean): ConsolidationStatus {
  return {
    vault: "work",
    settings,
    answered: settings.mode !== "unset",
    running: false,
    model_active: modelActive,
    model_label: modelActive ? "Claude (AI tool on the palaia server)" : "No model chosen",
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

/** A hub that keeps the state the step changes: the memory's answer, the
 * unanswered list, and the 409 it gives `completed` while one is open. */
function fakeHub(status: SetupStatus, { modelActive = true, zoneRefused = false } = {}) {
  const state = { status, settings: { ...UNSET }, modelActive };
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
          if (body.completed && (state.status.consolidation_unanswered?.length ?? 0) > 0) {
            return json(
              { detail: "Setup can't finish yet: answer whether palaia tidies up “work”." },
              409,
            );
          }
          state.status = { ...state.status, ...body };
          return json(state.status);
        case "GET /api/model":
          return json(MODEL);
        case "GET /api/ai-tools":
          return json({ available: false, reason: "no helper", helper: null, tools: [] });
        case "GET /api/vaults/work/consolidation":
          return json(tidying(state.settings, state.modelActive));
        case "PUT /api/vaults/work/consolidation":
          state.settings = body;
          state.status = { ...state.status, consolidation_unanswered: [] };
          return json(tidying(state.settings, state.modelActive));
        case "GET /api/timezone":
          return json({ timezone: null, zone: "UTC", now: "2026-07-01T05:30:00+00:00" });
        case "PUT /api/timezone":
          if (zoneRefused) {
            return json({ detail: "palaia does not know the time zone." }, 400);
          }
          return json({ timezone: body.timezone, zone: body.timezone, now: "2026-07-01T07:30:00+02:00" });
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

describe("first-run setup: the tidy-up step", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("asks per unanswered memory, needs an answer, and cannot be skipped or left", async () => {
    const hub = fakeHub(setUp());
    renderWizard();

    expect(await screen.findByRole("heading", { name: "Should palaia tidy up “work”?" })).toBeInTheDocument();
    expect(rail().getByRole("button", { name: /When to tidy up/ })).toBeInTheDocument();
    // Which model judges.
    expect(await screen.findByText("Judged by: Claude (AI tool on the palaia server)")).toBeInTheDocument();
    // Nothing is chosen for the person: the step needs an answer…
    const go = screen.getByRole("button", { name: /Save and continue/ });
    expect(go).toBeDisabled();
    for (const radio of screen.getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
    // …and there is no way around it: no skip, and setup cannot be left.
    expect(screen.queryByRole("button", { name: /skip/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Leave setup" })).not.toBeInTheDocument();
    expect(hub.calls.some((c) => c.method === "PUT")).toBe(false);

    // The safety sentence is part of the automatic answer.
    expect(screen.getByRole("radio", { name: /Tidy up automatically/ })).toHaveTextContent(
      "Nothing is deleted, and every change can be undone",
    );
    fireEvent.click(screen.getByRole("radio", { name: /Suggest changes for me to approve/ }));
    fireEvent.click(go);

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/vaults/work/consolidation",
      body: { ...UNSET, mode: "suggest", after_import: true },
    });
    expect(screen.getByRole("button", { name: "Leave setup" })).toBeInTheDocument();
  });

  it("saves 'Don't tidy up' as an answer, with nothing scheduled", async () => {
    const hub = fakeHub(setUp());
    renderWizard();

    fireEvent.click(await screen.findByRole("radio", { name: /Don't tidy up/ }));
    // Off needs no "when".
    expect(screen.queryByLabelText("After every import into this memory")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/vaults/work/consolidation",
      body: { ...UNSET, mode: "off", after_import: false },
    });
  });

  it("proposes the browser's time zone and keeps the one chosen (issue 1365)", async () => {
    const hub = fakeHub(setUp());
    renderWizard();
    const zone = await screen.findByLabelText("Time zone");
    expect(zone).toHaveValue(new Intl.DateTimeFormat().resolvedOptions().timeZone);
    fireEvent.change(zone, { target: { value: "Asia/Tokyo" } });
    fireEvent.click(screen.getByRole("radio", { name: /Don't tidy up/ }));
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/timezone",
      body: { timezone: "Asia/Tokyo" },
    });
  });

  it("finishes although this palaia does not know the zone (issue 1365)", async () => {
    const hub = fakeHub(setUp(), { zoneRefused: true });
    renderWizard();
    fireEvent.change(await screen.findByLabelText("Time zone"), { target: { value: "Asia/Tokyo" } });
    fireEvent.click(screen.getByRole("radio", { name: /Don't tidy up/ }));
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls.some((call) => call.method === "PUT" && /consolidation$/.test(call.path))).toBe(
      true,
    );
  });

  it("takes when to tidy up: after imports and a weekly schedule", async () => {
    const hub = fakeHub(setUp());
    renderWizard();

    fireEvent.click(await screen.findByRole("radio", { name: /Tidy up automatically/ }));
    fireEvent.click(screen.getByLabelText("After every import into this memory")); // on by default: off
    fireEvent.change(screen.getByLabelText("On a schedule"), { target: { value: "weekly" } });
    fireEvent.change(screen.getByLabelText("On"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("At"), { target: { value: "21:30" } });
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(hub.calls).toContainEqual({
      method: "PUT",
      path: "/api/vaults/work/consolidation",
      body: {
        ...UNSET,
        mode: "auto",
        after_import: false,
        schedule: { kind: "weekly", time: "21:30", weekday: 4 },
      },
    });
  });

  it("is still to do while there is no memory to answer for (issue 1399)", () => {
    const state = (status: SetupStatus) =>
      stepViews(status).find((view) => view.id === "consolidation")?.state;
    expect(state(setUp({ vaults: [], consolidation_unanswered: [] }))).toBe("todo");
    expect(state(setUp({ consolidation_unanswered: [] }))).toBe("done");
  });

  it("preselects Don't tidy up after No model, and nothing when a model runs (issue 1399)", async () => {
    fakeHub(setUp({ skipped: ["model"] }), { modelActive: false });
    renderWizard();

    expect(await screen.findByRole("radio", { name: /Don't tidy up/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("button", { name: /Save and continue/ })).toBeEnabled();
  });

  it("says nothing runs until a model is chosen, and still saves the answer", async () => {
    const hub = fakeHub(setUp(), { modelActive: false });
    renderWizard();

    expect(await screen.findByText("No model is chosen yet")).toBeInTheDocument();
    expect(screen.getByText(/Your answer is saved anyway/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: /Tidy up automatically/ }));
    fireEvent.click(screen.getByRole("button", { name: /Save and continue/ }));
    await waitFor(() =>
      expect(hub.calls.some((c) => c.method === "PUT" && c.path === "/api/vaults/work/consolidation")).toBe(true),
    );
  });

  it("shows the hub's reason when it refuses to finish the setup, and goes back to the question", async () => {
    // The page read the status before the memory was created elsewhere.
    const hub = fakeHub(setUp({ consolidation_unanswered: [] }));
    renderWizard();

    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    hub.state.status = { ...hub.state.status, consolidation_unanswered: ["work"] };
    fireEvent.click(screen.getByRole("button", { name: "Leave setup" }));

    expect(await screen.findByText(/answer whether palaia tidies up “work”/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Should palaia tidy up “work”?" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Leave setup" })).not.toBeInTheDocument();
  });

  it("is not asked again once answered, and is left out on a hub without it", async () => {
    fakeHub(setUp({ consolidation_unanswered: [] }));
    const first = renderWizard();
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(rail().getByRole("button", { name: /When to tidy up/ })).toBeInTheDocument();
    first.unmount();

    const old = setUp();
    delete old.consolidation_unanswered;
    fakeHub(old);
    renderWizard();
    expect(await screen.findByRole("heading", { name: /you're set up/i })).toBeInTheDocument();
    expect(rail().queryByRole("button", { name: /When to tidy up/ })).not.toBeInTheDocument();
  });
});
