import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { AgentRun, AgentToolsAvailable, AgentView, ModelView, TelegramStatus } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { LocaleProvider } from "../lib/LocaleProvider";
import { AgentDialog } from "./AgentDialog";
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

const TELEGRAM = {
  bots: [{ key: "ops", label: "Ops bot" }],
  routes: [{ bot: "ops", chat: "-200" }, { bot: "ops", chat: "*" }],
  recent: [
    { bot: "ops", chat_id: -100, chat_type: "group", chat_username: "opsroom" },
    { bot: "other", chat_id: -300, chat_type: "group", chat_username: null },
  ],
} as unknown as TelegramStatus;

const model = (choice: string) => ({ choice }) as ModelView;

beforeEach(() => {
  vi.spyOn(api, "agentToolsAvailable").mockResolvedValue(TOOLS);
  vi.spyOn(api, "telegramStatus").mockResolvedValue(TELEGRAM);
  vi.spyOn(api, "model").mockResolvedValue(model("tool"));
  vi.spyOn(api, "hubTimezone").mockRejectedValue(new ApiError("/x", 404, undefined));
});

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
    const preview = vi
      .spyOn(api, "previewAgent")
      .mockResolvedValue({ summary: "Agent “page-watch”: watches a page.\nRuns: hourly." });
    const create = vi.spyOn(api, "createAgent").mockResolvedValue(VIEW);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /watch a web page for changes/i }));
    const dialog = screen.getByRole("dialog", { name: "New agent" });
    expect(within(dialog).getByDisplayValue("page-watch")).toBeInTheDocument();
    // Issue 1377: none of the person's memories is chosen for them, and what
    // the job needs is asked for.
    const memory = await within(dialog).findByLabelText(/its memory/i);
    expect(memory).toHaveValue("");
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    expect(within(dialog).getByText(/The agent needs one for this job/)).toBeInTheDocument();
    expect(preview).not.toHaveBeenCalled();
    fireEvent.change(memory, { target: { value: "watch" } });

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

  it("asks for the bot and the chat the digest goes to, and offers the known ones (issue 1377)", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([]);
    const preview = vi.spyOn(api, "previewAgent").mockResolvedValue({ summary: "ok" });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /daily digest/i }));
    const dialog = screen.getByRole("dialog", { name: "New agent" });
    fireEvent.change(await within(dialog).findByLabelText(/its memory/i), { target: { value: "work" } });
    const bot = await within(dialog).findByLabelText("Telegram bot");
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    expect(within(dialog).getByText(/Without Telegram the digest reaches nobody/)).toBeInTheDocument();
    fireEvent.change(bot, { target: { value: "ops" } });
    expect(within(dialog).getByText("Choose the chat it writes to.")).toBeInTheDocument();
    expect(preview).not.toHaveBeenCalled();

    const chat = within(dialog).getByLabelText<HTMLSelectElement>("Chat");
    expect([...chat.options].map((option) => option.text)).toEqual([
      "Choose…",
      "Group @opsroom",
      "-200",
      "Another chat…",
    ]);
    fireEvent.change(chat, { target: { value: "-100" } });
    fireEvent.change(within(dialog).getByLabelText("Schedule"), { target: { value: "weekly" } });
    fireEvent.change(within(dialog).getByLabelText("At"), { target: { value: "08:30" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(preview).toHaveBeenCalled());
    const spec = preview.mock.calls[0]![1];
    expect(spec.tools?.telegram).toBe(true);
    expect(spec.reports_to?.telegram).toEqual([{ bot: "ops", chat: "-100" }]);
    expect(spec.triggers?.schedule).toEqual(["30 8 * * 1"]);
  });

  it("writes a recipe in the person's language (issue 1377)", async () => {
    render(
      <MemoryRouter>
        <LocaleProvider locale="de">
          <AgentDialog start={{ recipe: "digest" }} onClose={() => {}} onSaved={() => {}} />
        </LocaleProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByDisplayValue(/schick sie als eine Telegram-Nachricht/)).toBeInTheDocument();
    expect(screen.getByDisplayValue(/^Jeden Morgen/)).toBeInTheDocument();
  });

  it("says that no model is chosen, on the agent and in its form (issue 1377)", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([{ ...VIEW, model: { choice: "none" } }]);
    vi.spyOn(api, "model").mockResolvedValue(model("none"));
    mount();
    expect(await screen.findByText("No model is chosen")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Choose a model" })).toHaveAttribute("href", "/settings/model");
    expect(screen.queryByText("On")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "New agent" }));
    expect(await within(screen.getByRole("dialog")).findByText("No model is chosen")).toBeInTheDocument();
  });

  it("changes an agent and leaves alone what the form does not show (issue 1377)", async () => {
    const agent: AgentView["agent"] = {
      ...VIEW.agent,
      triggers: { schedule: ["0 7 1 * *"], events: [{ event: "note.created", condition: [] }] },
      tools: { ...VIEW.agent.tools, stash: true, addons: ["calendar"] },
      steps: [{ name: "load", script: "print(1)", image: "python@sha256:1", network: true, timeout_seconds: 90 }],
      reports_to: { telegram: [{ bot: "ops", chat: "@opsroom" }], dashboard: false },
    };
    vi.spyOn(api, "listAgents").mockResolvedValue([{ ...VIEW, agent }]);
    const preview = vi.spyOn(api, "previewAgent").mockResolvedValue({ summary: "changed" });
    const update = vi.spyOn(api, "updateAgent").mockResolvedValue(VIEW);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Change" }));
    const dialog = screen.getByRole("dialog", { name: "Change page-watch" });
    await within(dialog).findByLabelText("Chat");
    expect(within(dialog).getByLabelText("Own schedule")).toHaveValue("0 7 1 * *");
    fireEvent.change(within(dialog).getByLabelText(/^Purpose/), { target: { value: "Watch it." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    fireEvent.click(await within(dialog).findByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(update).toHaveBeenCalledWith("page-watch", {
        purpose: "Watch it.",
        instructions: agent.instructions,
        tools: agent.tools,
        triggers: agent.triggers,
        steps: agent.steps,
        // The public name could move to somebody else, the number can't.
        reports_to: { telegram: [{ bot: "ops", chat: "-100" }], dashboard: false },
      }),
    );
    expect(preview.mock.calls[0]![2]).toBe(true);
    expect(await screen.findByText("page-watch changed.")).toBeInTheDocument();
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
