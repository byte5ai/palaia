import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { AgentRun, AgentToolsAvailable, AgentView } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { PalaiaAgents } from "./PalaiaAgents";

function mount() {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/agents"]}>
        <PalaiaAgents />
      </MemoryRouter>
    </ToastProvider>,
  );
}

const TOOLS: AgentToolsAvailable = {
  memories: ["watch", "work"],
  addons: [],
  built_in: {},
  telegram_chats_routed: [],
  note: "",
};

const RUN: AgentRun = {
  id: 3,
  agent: "page-watch",
  trigger: "schedule",
  trigger_detail: "schedule 0 * * * *",
  started_at: "2026-12-15T07:00:00Z",
  finished_at: "2026-12-15T07:00:20Z",
  duration_seconds: 20,
  outcome: "failed",
  detail: "script step 'fetch' failed (exit code 1): no route to host",
  tools_called: [],
  messages_sent: 0,
  proactive_messages: 0,
  cost_usd: 0,
  test: false,
};

const VIEW: AgentView = {
  agent: {
    name: "page-watch",
    purpose: "Watch a web page and tell me when it changes.",
    instructions: "…",
    mode: "model",
    model: null,
    tools: { memory: "watch", stash: false, telegram: true, messenger: true, addons: [] },
    triggers: { schedule: ["0 * * * *"], events: [] },
    steps: [],
    reports_to: { telegram: [{ bot: "ops", chat: "-100" }], dashboard: true },
    limits: {
      max_run_seconds: 300,
      max_runs_per_day: 24,
      max_turns: null,
      monthly_budget_usd: 5,
      max_proactive_messages_per_day: 5,
    },
    timezone: null,
    enabled: true,
    created_at: "2026-12-15T06:00:00Z",
    updated_at: "2026-12-15T06:00:00Z",
  },
  running: false,
  queued: 0,
  last_run: RUN,
  failing: false,
  next_run: "2026-12-15T08:00:00Z",
  telegram_chats: [{ bot: "ops", chat: "-555" }],
  messenger_handle: "agent-page-watch",
  model: null,
  spent_this_month_usd: 0,
  summary: "Agent “page-watch”: …",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Agents (SPEC-704)", () => {
  it("says so when the server runs no agents", async () => {
    vi.spyOn(api, "listAgents").mockRejectedValue(new ApiError("/api/agents", 404, undefined));
    mount();
    expect(await screen.findByText("This server runs no agents")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New agent" })).not.toBeInTheDocument();
  });

  it("offers recipes; a new agent is shown as palaia's summary before it is created", async () => {
    const list = vi.spyOn(api, "listAgents").mockResolvedValue([]);
    vi.spyOn(api, "agentToolsAvailable").mockResolvedValue(TOOLS);
    const preview = vi
      .spyOn(api, "previewAgent")
      .mockResolvedValue({ summary: "Agent “page-watch”: watches a page.\nRuns: hourly." });
    const create = vi.spyOn(api, "createAgent").mockResolvedValue(VIEW);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /watch a web page for changes/i }));
    const dialog = screen.getByRole("dialog", { name: "New agent" });
    expect(within(dialog).getByDisplayValue("page-watch")).toBeInTheDocument();
    await waitFor(() =>
      expect((within(dialog).getByLabelText(/its memory/i) as HTMLSelectElement).value).toBe(
        "watch",
      ),
    );

    // Nothing is created before the summary was shown.
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    expect(await within(dialog).findByText(/Runs: hourly/)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    const [name, spec] = preview.mock.calls[0];
    expect(name).toBe("page-watch");
    expect(spec.steps?.[0]?.network).toBe(true);
    expect(spec.triggers?.schedule).toEqual(["0 * * * *"]);
    expect(spec.tools?.telegram).toBe(false);

    // A change makes the summary stale: it has to be checked again.
    fireEvent.change(within(dialog).getByLabelText(/^name/i), { target: { value: "tenders" } });
    expect(within(dialog).queryByText(/Runs: hourly/)).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    await within(dialog).findByText(/Runs: hourly/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create.mock.calls[0][0]).toBe("tenders");
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
  });

  it("lists an agent with its runs, and runs, tests and switches it", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([VIEW]);
    vi.spyOn(api, "agentRuns").mockResolvedValue([RUN]);
    const run = vi.spyOn(api, "runAgent").mockResolvedValue({ state: "started" });
    const toggle = vi.spyOn(api, "setAgentEnabled").mockResolvedValue({
      ...VIEW,
      agent: { ...VIEW.agent, enabled: false },
    });
    const test = vi.spyOn(api, "testAgent").mockResolvedValue({
      run: { ...RUN, id: 4, trigger: "test", test: true, outcome: "ok", detail: "" },
      messages: [{ bot: "ops", chat: "-100", text: "The page changed." }],
    });

    mount();
    expect(await screen.findByText("page-watch")).toBeInTheDocument();
    expect(screen.getByText(/Answers in Telegram: ops\/-555/)).toBeInTheDocument();
    expect(screen.getByText("Answers in the messenger as agent-page-watch")).toBeInTheDocument();
    expect(screen.getByText(/Last run failed/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Runs" }));
    expect(await screen.findByText(/no route to host/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Run now" }));
    await waitFor(() => expect(run).toHaveBeenCalledWith("page-watch"));

    fireEvent.click(screen.getByRole("switch"));
    await waitFor(() => expect(toggle).toHaveBeenCalledWith("page-watch", false));

    fireEvent.click(screen.getByRole("button", { name: "Dry run" }));
    const dialog = screen.getByRole("dialog", { name: "Dry run of page-watch" });
    fireEvent.change(within(dialog).getByLabelText(/message to hand it/i), {
      target: { value: "pretend it changed" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Start dry run" }));
    expect(await within(dialog).findByText(/The page changed\./)).toBeInTheDocument();
    expect(test).toHaveBeenCalledWith("page-watch", "pretend it changed");
  });

  it("marks an agent that keeps failing and says what to do, until a run succeeds (issue 1288)", async () => {
    const list = vi.spyOn(api, "listAgents").mockResolvedValue([{ ...VIEW, failing: true }]);
    vi.spyOn(api, "runAgent").mockResolvedValue({ state: "started" });

    mount();
    expect(await screen.findByText("Keeps failing")).toBeInTheDocument();
    expect(screen.getByText(/The last three runs of this agent all failed/)).toBeInTheDocument();

    list.mockResolvedValue([{ ...VIEW, last_run: { ...RUN, outcome: "ok", detail: "" } }]);
    fireEvent.click(screen.getByRole("button", { name: "Run now" }));
    expect(await screen.findByText("On")).toBeInTheDocument();
    expect(screen.queryByText("Keeps failing")).toBeNull();
    expect(screen.queryByText(/The last three runs/)).toBeNull();
  });

  it("deletes only after saying what goes and what stays", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([VIEW]);
    const remove = vi.spyOn(api, "deleteAgent").mockResolvedValue(undefined);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    const dialog = screen.getByRole("dialog", { name: "Delete page-watch?" });
    expect(within(dialog).getByText(/Its memory stays/)).toBeInTheDocument();
    expect(remove).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("page-watch"));
  });

  it("says in the dialog what still uses the agent (issue 1392)", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([VIEW]);
    vi.spyOn(api, "deleteAgent").mockRejectedValue(
      new ApiError("/x", 409, { detail: "still used by: Telegram rule ops/-1" }),
    );
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    const dialog = screen.getByRole("dialog", { name: "Delete page-watch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Telegram rule ops/-1");
  });
});
