/**
 * Agent rules (SPEC-710 "Dashboard", "Tests": rules list by level, editor
 * validation, preview meter, computers states, a11y). The hub is mocked at
 * the API client, as in `Targets.test.tsx`.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type {
  AgentDevice,
  AgentHook,
  AgentHookEvent,
  AgentProject,
  AgentRuleRow,
  AgentRulesApp,
  AgentRulesOverview,
  AgentRulesPreview,
} from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { AgentRules } from "./AgentRules";
import { AGENT_DEVICES_REFRESH_MS } from "./context";

const STAMP = { at: "2026-12-20T10:00:00Z", by: "owner" };
const ALL_EVENTS: AgentHookEvent[] = [
  "session_start",
  "user_prompt",
  "pre_tool_use",
  "post_tool_use",
  "stop",
  "session_end",
];

/** The catalog as the hub answers it (`routes.overview`). */
const APPS: AgentRulesApp[] = [
  { id: "claude-code-cli", name: "Claude Code", channel: "hook", hook_events: ALL_EVENTS },
  { id: "codex", name: "Codex", channel: "hook", hook_events: ALL_EVENTS },
  { id: "gemini-cli", name: "Gemini CLI", channel: "hook", hook_events: ALL_EVENTS },
  {
    id: "antigravity",
    name: "Antigravity",
    channel: "hook",
    hook_events: ["session_start", "pre_tool_use", "post_tool_use", "stop"],
  },
  { id: "claude-desktop", name: "Claude Desktop", channel: "instructions", hook_events: [] },
  { id: "claude-ai", name: "Claude (web and mobile)", channel: "instructions", hook_events: [] },
  { id: "chatgpt", name: "ChatGPT", channel: "instructions", hook_events: [] },
  { id: "grok", name: "Grok", channel: "instructions", hook_events: [] },
  { id: "lm-studio", name: "LM Studio", channel: "instructions", hook_events: [] },
  { id: "generic", name: "Other apps", channel: "instructions", hook_events: [] },
];

function rule(id: string, text: string, extra: Partial<AgentRuleRow> = {}): AgentRuleRow {
  return {
    id,
    text,
    kind: "always",
    when: null,
    recall: null,
    project: null,
    apps: [],
    overrides: [],
    reason: "",
    review_by: null,
    enabled: true,
    removed: false,
    order: 1,
    version: 1,
    created: STAMP,
    updated: STAMP,
    review_due: false,
    ...extra,
  };
}

function project(id: string, name: string): AgentProject {
  return {
    id,
    name,
    remotes: [`github.com/acme/${id}`],
    paths: [],
    text: { body: "", version: 0, updated: null },
    version: 1,
    created: STAMP,
    updated: STAMP,
  };
}

const GLOBAL = rule("r-1", "Commit messages are in English.");
const CODEX = rule("r-2", "Run the linter before you finish.", { apps: ["codex"], order: 2 });
const PROJECT = rule("r-3", "Use pnpm in this repo.", { project: "palaia", order: 3 });
const PROJECT_CODEX = rule("r-4", "Codex: never touch the lockfile.", {
  project: "palaia",
  apps: ["codex"],
  order: 4,
  review_by: "2026-12-01",
  review_due: true,
});
const OTHER_PROJECT = rule("r-5", "Deploy only on Fridays.", { project: "site", order: 5 });
/** A peer of r-4 on the same level: never offered to it as more general. */
const PROJECT_GEMINI = rule("r-6", "Gemini: answer in English.", {
  project: "palaia",
  apps: ["gemini-cli"],
  order: 6,
});

const HOOK: AgentHook = {
  id: "h-1",
  name: "format-on-edit",
  event: "post_tool_use",
  matcher: "Edit|Write",
  command: 'npx prettier --write "$FILE"',
  timeout_s: 30,
  apps: ["claude-code-cli", "codex"],
  enabled: true,
  removed: false,
  version: 2,
  sha: "abc",
  created: STAMP,
  updated: STAMP,
};

function overview(extra: Partial<AgentRulesOverview> = {}): AgentRulesOverview {
  return {
    revision: 7,
    settings: { briefing_max_chars: 6000, instructions_digest: true },
    limits: { briefing_min: 1000, briefing_max: 9000 },
    longest_briefing: { chars: 420, app: "codex", project: "palaia" },
    rules: [GLOBAL, CODEX, PROJECT, PROJECT_CODEX, OTHER_PROJECT, PROJECT_GEMINI],
    projects: [project("palaia", "palaia"), project("site", "Website")],
    global_text: { body: "", version: 0, updated: null },
    hooks: [HOOK],
    apps: APPS,
    ...extra,
  };
}

function preview(extra: Partial<AgentRulesPreview> = {}): AgentRulesPreview {
  return {
    app: "claude-code-cli",
    project: null,
    briefing: "## palaia rules\n- Commit messages are in English.",
    chars: 52,
    budget: 6000,
    left_out: [],
    user_file_block: null,
    project_file_block: null,
    ...extra,
  };
}

const LAPTOP: AgentDevice = {
  id: "dev_1",
  name: "work laptop",
  platform: "darwin-arm64",
  stopped: false,
  reported_at: new Date(Date.now() - 120_000).toISOString(),
  report: {
    revision: 7,
    apps: [{ app: "codex", mode: "hook", files: true }],
    files: [
      { slot: "codex", level: "user", apps: ["codex"], path: "~/.codex/AGENTS.md", state: "in_sync" },
      {
        slot: "agents",
        level: "project",
        apps: ["codex"],
        repo: "abc123def456",
        path: "~/code/palaia/AGENTS.md",
        state: "changed",
      },
    ],
    hooks: [
      { id: "h-1", app: "codex", approved_version: 1, pending_version: 2, state: "waiting" },
      { id: "h-1", app: "claude-code-cli", approved_version: 2, pending_version: null, state: "approved" },
    ],
  },
};

function mount(path = "/agent-rules") {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[path]}>
        <AgentRules />
      </MemoryRouter>
    </ToastProvider>,
  );
}

function level(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

beforeEach(() => {
  vi.spyOn(api, "agentRules").mockResolvedValue(overview());
  vi.spyOn(api, "previewAgentRules").mockResolvedValue(preview());
  vi.spyOn(api, "agentRuleDevices").mockResolvedValue([]);
  // SignInRequired reads these; none is what a test checks.
  vi.spyOn(api, "mode").mockRejectedValue(new Error("not needed"));
  vi.spyOn(api, "setupStatus").mockRejectedValue(new Error("not needed"));
  vi.spyOn(api, "ownerAccount").mockResolvedValue({ configured: true });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Agent rules › Rules", () => {
  it("groups the rules by the four levels, most general first", async () => {
    mount();
    await screen.findByText(GLOBAL.text);

    const names = screen.getAllByRole("region").map((region) => region.getAttribute("aria-labelledby"));
    expect(names).toHaveLength(4);
    expect(within(level("Every app")).getByText(GLOBAL.text)).toBeInTheDocument();
    expect(within(level("Every app")).queryByText(CODEX.text)).toBeNull();
    expect(within(level("Some apps")).getByText(CODEX.text)).toBeInTheDocument();
    expect(within(level("Some apps")).getByText("Only for Codex")).toBeInTheDocument();
    expect(within(level("Project")).getByText(PROJECT.text)).toBeInTheDocument();
    expect(within(level("Project")).getByText(OTHER_PROJECT.text)).toBeInTheDocument();
    const specific = level("Project + some apps");
    expect(within(specific).getByText(PROJECT_CODEX.text)).toBeInTheDocument();
    expect(within(specific).getByText(PROJECT_GEMINI.text)).toBeInTheDocument();
    expect(within(specific).getByText("Due for review")).toBeInTheDocument();
    expect(within(level("Every app")).queryByText("Due for review")).toBeNull();
  });

  it("filters by app and project: what applies there", async () => {
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.change(screen.getByLabelText("In project"), { target: { value: "palaia" } });
    expect(screen.getByText(PROJECT.text)).toBeInTheDocument();
    expect(screen.queryByText(OTHER_PROJECT.text)).toBeNull();
    expect(screen.getByText(GLOBAL.text)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Show rules for"), { target: { value: "claude-code-cli" } });
    expect(screen.queryByText(CODEX.text)).toBeNull();
    expect(screen.queryByText(PROJECT_CODEX.text)).toBeNull();
    expect(screen.getByText(PROJECT.text)).toBeInTheDocument();
  });

  it("refuses a situational rule without a when, then sends the whole rule", async () => {
    const create = vi.spyOn(api, "createAgentRule").mockResolvedValue(GLOBAL);
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    const dialog = screen.getByRole("dialog", { name: "Add an agent rule" });
    fireEvent.change(within(dialog).getByLabelText("Rule"), {
      target: { value: "Check the release checklist." },
    });
    fireEvent.click(within(dialog).getByRole("radio", { name: "In a situation" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Add rule" }));
    expect(within(dialog).getByText(/needs a “when”/)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("When"), { target: { value: "before a release" } });
    fireEvent.change(within(dialog).getByLabelText(/What to look up in palaia/), {
      target: { value: "release checklist" },
    });
    fireEvent.change(within(dialog).getByLabelText("Project"), { target: { value: "palaia" } });
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "Codex" }));
    fireEvent.click(within(dialog).getByRole("checkbox", { name: new RegExp(PROJECT.text) }));
    fireEvent.change(within(dialog).getByLabelText(/Review on/), { target: { value: "2027-03-01" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add rule" }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      text: "Check the release checklist.",
      kind: "situational",
      when: "before a release",
      recall: "release checklist",
      project: "palaia",
      apps: ["codex"],
      overrides: ["r-3"],
      reason: "",
      review_by: "2027-03-01",
      enabled: true,
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("offers only less specific rules to override, of no project or the same one", async () => {
    mount();
    await screen.findByText(GLOBAL.text);

    // A rule for some apps (level 2) can replace only rules for every app.
    const row = screen.getByTestId("rule-r-2");
    fireEvent.click(within(row).getByRole("button", { name: "Edit" }));
    let dialog = screen.getByRole("dialog", { name: "Change this rule" });
    let group = within(dialog).getByRole("group", { name: "Replaces more general rules" });
    expect(within(group).getAllByRole("checkbox").map((box) => box.closest("label")!.textContent)).toEqual([
      expect.stringContaining(GLOBAL.text),
    ]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // In project palaia for Codex (level 4): levels 1–3, but not site's rule.
    fireEvent.click(within(screen.getByTestId("rule-r-4")).getByRole("button", { name: "Edit" }));
    dialog = screen.getByRole("dialog", { name: "Change this rule" });
    group = within(dialog).getByRole("group", { name: "Replaces more general rules" });
    const offered = within(group)
      .getAllByRole("checkbox")
      .map((box) => box.closest("label")!.textContent ?? "");
    expect(offered).toHaveLength(3);
    expect(offered.join("\n")).toContain(GLOBAL.text);
    expect(offered.join("\n")).toContain(CODEX.text);
    expect(offered.join("\n")).toContain(PROJECT.text);
    expect(offered.join("\n")).not.toContain(OTHER_PROJECT.text);
    expect(offered.join("\n")).not.toContain(PROJECT_GEMINI.text);

    // A rule for every app with no project has nothing more general.
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.click(within(screen.getByTestId("rule-r-1")).getByRole("button", { name: "Edit" }));
    dialog = screen.getByRole("dialog", { name: "Change this rule" });
    expect(within(dialog).queryByRole("group", { name: "Replaces more general rules" })).toBeNull();
    expect(within(dialog).getByText(/no more general rule/)).toBeInTheDocument();
  });

  it("shows the hub's sentence when a save would make a briefing too long", async () => {
    const detail =
      "With this change the briefing for Codex in palaia would be 6120 characters long, over your limit of 6000.";
    vi.spyOn(api, "createAgentRule").mockRejectedValue(
      new ApiError("/api/agent-rules/rules", 400, { detail }),
    );
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    const dialog = screen.getByRole("dialog", { name: "Add an agent rule" });
    fireEvent.change(within(dialog).getByLabelText("Rule"), { target: { value: "A long rule." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add rule" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(detail);
  });

  it("switches a rule off with the whole rule, and asks for sign-in on 403", async () => {
    const update = vi
      .spyOn(api, "updateAgentRule")
      .mockRejectedValue(new ApiError("/api/agent-rules/rules/r-1", 403, { detail: "owner only" }));
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.click(screen.getByRole("switch", { name: GLOBAL.text }));
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith("r-1", expect.objectContaining({ text: GLOBAL.text, enabled: false }));
    expect(await screen.findByTestId("agent-rules-need-sign-in")).toHaveTextContent(
      "Changing agent rules needs dashboard sign-in",
    );
  });

  it("shows the briefing with its length against the limit", async () => {
    vi.spyOn(api, "previewAgentRules").mockResolvedValue(preview({ chars: 5500, budget: 6000 }));
    mount("/agent-rules?view=apps");

    const meter = await screen.findByTestId("agentrules-meter");
    expect(meter).toHaveTextContent("5500 of 6000 characters");
    expect(meter).toHaveTextContent("Close to the limit");
    expect(screen.getByText(/## palaia rules/)).toBeInTheDocument();
    expect(api.previewAgentRules).toHaveBeenCalledWith("claude-code-cli", null);

    vi.spyOn(api, "previewAgentRules").mockResolvedValue(preview({ chars: 6100, budget: 6000 }));
    fireEvent.change(screen.getByLabelText("App"), { target: { value: "codex" } });
    await waitFor(() => expect(meter).toHaveTextContent("6100 of 6000 characters"));
    expect(meter).toHaveTextContent("Over the limit");
    expect(api.previewAgentRules).toHaveBeenLastCalledWith("codex", null);
  });

  it("imports pasted text: a preview first, then all rules at once", async () => {
    const run = vi
      .spyOn(api, "importAgentRules")
      .mockResolvedValueOnce({ applied: false, rule_ids: [], rules: ["Use tabs.", "Write tests first."] })
      .mockResolvedValueOnce({ applied: true, rule_ids: ["r-8", "r-9"], rules: [] });
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.click(screen.getByRole("button", { name: "Import from text" }));
    const dialog = screen.getByRole("dialog", { name: "Import rules from text" });
    fireEvent.change(within(dialog).getByLabelText("Text"), {
      target: { value: "- Use tabs.\n- Write tests first." },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Show the rules" }));

    expect(await within(dialog).findByText("palaia found 2 rules in the text:")).toBeInTheDocument();
    expect(within(dialog).getByText("Write tests first.")).toBeInTheDocument();
    expect(run).toHaveBeenLastCalledWith(expect.objectContaining({ apply: false, project: null, apps: [] }));

    fireEvent.click(within(dialog).getByRole("button", { name: "Add 2 rules" }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(2));
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({ text: "- Use tabs.\n- Write tests first.", apply: true }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("imports only the text it showed: a preview that arrives after a change is dropped", async () => {
    let answer: (value: { applied: boolean; rule_ids: string[]; rules: string[] }) => void = () => {};
    const run = vi
      .spyOn(api, "importAgentRules")
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            answer = resolve;
          }),
      )
      .mockResolvedValueOnce({ applied: false, rule_ids: [], rules: ["Rule B."] })
      .mockResolvedValueOnce({ applied: true, rule_ids: ["r-8"], rules: [] });
    mount();
    await screen.findByText(GLOBAL.text);

    fireEvent.click(screen.getByRole("button", { name: "Import from text" }));
    const dialog = screen.getByRole("dialog", { name: "Import rules from text" });
    const field = within(dialog).getByLabelText("Text");
    fireEvent.change(field, { target: { value: "- Rule A." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Show the rules" }));
    // The text changes while the preview for "Rule A." is on its way.
    fireEvent.change(field, { target: { value: "- Rule B." } });
    await act(async () => answer({ applied: false, rule_ids: [], rules: ["Rule A."] }));

    // The late answer describes text that is gone: nothing to confirm.
    expect(within(dialog).queryByText("Rule A.")).toBeNull();
    expect(within(dialog).queryByRole("button", { name: "Add 1 rule" })).toBeNull();

    fireEvent.click(within(dialog).getByRole("button", { name: "Show the rules" }));
    expect(await within(dialog).findByText("Rule B.")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add 1 rule" }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(3));
    expect(run).toHaveBeenLastCalledWith(expect.objectContaining({ text: "- Rule B.", apply: true }));
  });
});

describe("Agent rules › Projects", () => {
  it("adds a project with its git addresses and folders", async () => {
    const create = vi.spyOn(api, "createAgentProject").mockResolvedValue(project("api", "API"));
    mount("/agent-rules?view=projects");
    await screen.findByTestId("project-palaia");

    fireEvent.click(screen.getByRole("button", { name: "Add project" }));
    const dialog = screen.getByRole("dialog", { name: "Add a project" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add project" }));
    expect(within(dialog).getByText(/Use lower-case letters/)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText("Short name"), { target: { value: "api" } });
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "API" } });
    fireEvent.change(within(dialog).getByLabelText("Git addresses"), {
      target: { value: "github.com/acme/api\n\ngit@github.com:acme/api-docs.git\n" },
    });
    fireEvent.change(within(dialog).getByLabelText(/Folders/), { target: { value: "~/code/api" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add project" }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      id: "api",
      name: "API",
      remotes: ["github.com/acme/api", "git@github.com:acme/api-docs.git"],
      paths: ["~/code/api"],
    });
  });

  it("says why a project with rules can't be deleted (409)", async () => {
    const detail = "Project palaia still has rules: r-3, r-4. Remove them or move them to another project first.";
    const remove = vi
      .spyOn(api, "deleteAgentProject")
      .mockRejectedValue(new ApiError("/api/agent-rules/projects/palaia", 409, { detail }));
    mount("/agent-rules?view=projects");
    const card = await screen.findByTestId("project-palaia");

    fireEvent.click(within(card).getByRole("button", { name: "Delete" }));
    const confirm = screen.getByRole("dialog", { name: "Delete palaia?" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Delete project" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith("palaia"));
    expect(await within(confirm).findByRole("alert")).toHaveTextContent(detail);
  });

  it("saves a project's agent text", async () => {
    const save = vi
      .spyOn(api, "setProjectAgentText")
      .mockResolvedValue({ body: "Use pnpm.", version: 1, updated: STAMP });
    mount("/agent-rules?view=projects");
    const card = await screen.findByTestId("project-palaia");

    fireEvent.change(within(card).getByLabelText("Text"), { target: { value: "Use pnpm." } });
    fireEvent.click(within(card).getByRole("button", { name: "Save text" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("palaia", "Use pnpm."));
  });

  it("keeps what is typed while a save runs: the text waits until the new version is in", async () => {
    let done: () => void = () => {};
    const save = vi.spyOn(api, "setProjectAgentText").mockImplementation(
      () =>
        new Promise((resolve) => {
          done = () => resolve({ body: "Use pnpm.", version: 1, updated: STAMP });
        }),
    );
    mount("/agent-rules?view=projects");
    const card = await screen.findByTestId("project-palaia");
    const field = within(card).getByLabelText("Text");
    fireEvent.change(field, { target: { value: "Use pnpm." } });
    fireEvent.click(within(card).getByRole("button", { name: "Save text" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("palaia", "Use pnpm."));

    // While the save and the refresh after it run, the text takes no input
    // the new version would throw away.
    expect(within(card).getByLabelText("Text")).toHaveAttribute("readonly");
    vi.mocked(api.agentRules).mockResolvedValue(
      overview({
        projects: overview().projects.map((p) =>
          p.id === "palaia" ? { ...p, text: { body: "Use pnpm.", version: 1, updated: STAMP } } : p,
        ),
      }),
    );
    await act(async () => done());
    await waitFor(() =>
      expect(within(screen.getByTestId("project-palaia")).getByLabelText("Text")).not.toHaveAttribute("readonly"),
    );
    const fresh = within(screen.getByTestId("project-palaia")).getByLabelText("Text");
    expect(fresh).toHaveValue("Use pnpm.");
    fireEvent.change(fresh, { target: { value: "Use pnpm. Run the tests." } });
    expect(fresh).toHaveValue("Use pnpm. Run the tests.");
  });
});

describe("Agent rules › history", () => {
  it("lists versions newest first and restores one", async () => {
    vi.spyOn(api, "agentRules").mockResolvedValue(
      overview({ rules: [{ ...GLOBAL, version: 2 }] }),
    );
    vi.spyOn(api, "agentRuleHistory").mockResolvedValue([
      { version: 2, at: "2026-12-21T09:00:00Z", by: "admin-tool:codex (laptop)", change: "edited", restored_from: null, snapshot: { text: "Commit messages are in English." } },
      { version: 1, at: "2026-12-20T09:00:00Z", by: "owner", change: "created", restored_from: null, snapshot: { text: "Commits in English." } },
    ]);
    const restore = vi.spyOn(api, "restoreAgentRule").mockResolvedValue(GLOBAL);
    mount();
    const row = await screen.findByTestId("rule-r-1");

    fireEvent.click(within(row).getByRole("button", { name: "History" }));
    const dialog = screen.getByRole("dialog", { name: "Earlier versions" });
    const items = await within(dialog).findAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Version 2 · Changed");
    expect(items[0]).toHaveTextContent("AI app (codex (laptop))");
    expect(items[0]).toHaveTextContent("Current");
    expect(items[1]).toHaveTextContent("Version 1 · Created");
    expect(items[1]).toHaveTextContent("Owner");

    fireEvent.click(within(dialog).getByRole("button", { name: "Restore version 1" }));
    await waitFor(() => expect(restore).toHaveBeenCalledWith("r-1", 1));
  });
});

describe("Agent rules › Hooks", () => {
  it("offers only the moments the chosen apps have", async () => {
    mount("/agent-rules?view=hooks");
    await screen.findByTestId("hook-h-1");

    fireEvent.click(screen.getByRole("button", { name: "Add hook" }));
    const dialog = screen.getByRole("dialog", { name: "Add a hook" });
    const options = () =>
      Array.from((within(dialog).getByLabelText("When it runs") as HTMLSelectElement).options).map(
        (option) => option.textContent,
      );
    // All four hook apps start ticked: every moment one of them has.
    expect(options()).toContain("When you send a message");

    for (const name of ["Claude Code CLI", "Codex", "Gemini CLI"]) {
      fireEvent.click(within(dialog).getByRole("checkbox", { name }));
    }
    expect(options()).toEqual([
      "When a session starts",
      "Before a tool runs",
      "After a tool ran",
      "When the AI app finishes its answer",
    ]);

    fireEvent.click(within(dialog).getByRole("checkbox", { name: "Codex" }));
    expect(options()).toContain("When you send a message");
    expect(options()).toContain("When a session ends");
    // Only the hook apps are offered.
    expect(within(dialog).queryByRole("checkbox", { name: "ChatGPT" })).toBeNull();
  });

  it("sends the hook and shows each computer's approval", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([LAPTOP]);
    const create = vi.spyOn(api, "createAgentHook").mockResolvedValue(HOOK);
    mount("/agent-rules?view=hooks");
    const row = await screen.findByTestId("hook-h-1");

    expect(await within(row).findByText("Waiting for approval")).toBeInTheDocument();
    expect(within(row).getByText("work laptop · Codex")).toBeInTheDocument();
    expect(within(row).getByText("Approved")).toBeInTheDocument();
    expect(screen.getAllByText("palaia agents approve").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Add hook" }));
    const dialog = screen.getByRole("dialog", { name: "Add a hook" });
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "lint" } });
    fireEvent.change(within(dialog).getByLabelText("When it runs"), { target: { value: "stop" } });
    fireEvent.change(within(dialog).getByLabelText("Command"), { target: { value: "npm run lint" } });
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "Antigravity" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Add hook" }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      name: "lint",
      event: "stop",
      matcher: "",
      command: "npm run lint",
      timeout_s: 30,
      apps: ["claude-code-cli", "codex", "gemini-cli"],
      enabled: true,
    });
  });
});

describe("Agent rules › Hooks on computers", () => {
  function reporting(hooks: NonNullable<AgentDevice["report"]>["hooks"]): AgentDevice {
    return { ...LAPTOP, report: { ...LAPTOP.report, hooks } };
  }

  it("does not show an earlier version's approval for the command shown now", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([
      reporting([{ id: "h-1", app: "codex", approved_version: 1, pending_version: null, state: "approved" }]),
    ]);
    mount("/agent-rules?view=hooks");
    const row = await screen.findByTestId("hook-h-1");

    expect(await within(row).findByText("Not synced yet")).toBeInTheDocument();
    expect(within(row).getByText(/Version 2 reaches this computer.*Version 1 is approved there now/)).toBeInTheDocument();
    expect(within(row).queryByText("Approved")).toBeNull();
  });

  it("says when a computer could not write the hook", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([
      reporting([
        { id: "h-1", app: "codex", approved_version: 2, pending_version: null, state: "error", detail: "read-only" },
      ]),
    ]);
    mount("/agent-rules?view=hooks");
    const row = await screen.findByTestId("hook-h-1");
    expect(await within(row).findByText("Settings file could not be written")).toBeInTheDocument();
  });
});

describe("Agent rules › Computers", () => {
  it("shows a computer that removed palaia as not set up, with the way to set it up", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([
      { ...LAPTOP, report: { revision: 0, apps: [], files: [], hooks: [] } },
    ]);
    mount("/agent-rules?view=computers");
    const card = await screen.findByTestId("computer-dev_1");
    expect(within(card).getByText("Not set up")).toBeInTheDocument();
    expect(within(card).queryByText("In sync")).toBeNull();
    expect(within(card).getByText("palaia agents setup")).toBeInTheDocument();
  });

  it("asks for attention when only a hook could not be written", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([
      { ...LAPTOP, report: { ...LAPTOP.report, files: [], hooks: [{ id: "briefing", app: "codex", approved_version: null, pending_version: null, state: "error" }] } },
    ]);
    mount("/agent-rules?view=computers");
    const card = await screen.findByTestId("computer-dev_1");
    expect(within(card).getByText("Needs attention")).toBeInTheDocument();
  });

  it("shows each file's state and the hooks waiting, and stops on a computer", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([LAPTOP]);
    const stop = vi
      .spyOn(api, "stopAgentRulesOnDevice")
      .mockResolvedValue({ stopped: true, report: null, reported_at: null });
    mount("/agent-rules?view=computers");

    const card = await screen.findByTestId("computer-dev_1");
    expect(within(card).getByText("Needs attention")).toBeInTheDocument();
    expect(within(card).getByText("Last report 2 min ago", { exact: false })).toBeInTheDocument();
    expect(within(card).getByText("Codex: rules by hook, agent text in its file")).toBeInTheDocument();
    const table = within(card).getByRole("table", { name: "Files palaia keeps on this computer" });
    const fileRow = (path: string) => within(table).getByText(path).closest("tr")!;
    expect(within(fileRow("~/.codex/AGENTS.md")).getByText("In sync")).toBeInTheDocument();
    expect(within(fileRow("~/code/palaia/AGENTS.md")).getByText("Changed here")).toBeInTheDocument();
    expect(within(card).getByText("format-on-edit in Codex")).toBeInTheDocument();

    fireEvent.click(within(card).getByRole("button", { name: "Stop on this computer" }));
    const confirm = screen.getByRole("dialog", { name: "Stop agent rules on work laptop?" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Stop on this computer" }));
    await waitFor(() => expect(stop).toHaveBeenCalledWith("dev_1"));
  });

  it("offers Resume on a stopped computer and says to sync it once", async () => {
    vi.spyOn(api, "agentRuleDevices").mockResolvedValue([{ ...LAPTOP, stopped: true }]);
    const resume = vi
      .spyOn(api, "resumeAgentRulesOnDevice")
      .mockResolvedValue({ stopped: false, report: null, reported_at: null });
    mount("/agent-rules?view=computers");

    const card = await screen.findByTestId("computer-dev_1");
    expect(within(card).getByText("Stopped")).toBeInTheDocument();
    expect(within(card).getByText(/run palaia agents sync on that computer once/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(resume).toHaveBeenCalledWith("dev_1"));
  });

  it("explains the two steps when no computer is set up", async () => {
    mount("/agent-rules?view=computers");

    expect(await screen.findByText("No computer is set up yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Settings › Devices" })).toHaveAttribute(
      "href",
      "/settings/devices",
    );
    expect(screen.getByText("palaia agents setup")).toBeInTheDocument();
  });

  it("reads the computers again every few seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const read = vi.spyOn(api, "agentRuleDevices").mockResolvedValue([LAPTOP]);
    mount("/agent-rules?view=computers");
    await screen.findByTestId("computer-dev_1");
    const before = read.mock.calls.length;

    await act(async () => {
      await vi.advanceTimersByTimeAsync(AGENT_DEVICES_REFRESH_MS + 100);
    });
    expect(read.mock.calls.length).toBeGreaterThan(before);
  });
});

describe("Agent rules › states", () => {
  it("says so when this palaia has no agent rules (404)", async () => {
    vi.spyOn(api, "agentRules").mockRejectedValue(new ApiError("/api/agent-rules", 404, undefined));
    mount();
    expect(await screen.findByText("Agent rules are turned off on this palaia.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add rule" })).toBeNull();
  });

  it("shows a failure as a failure, with Try again", async () => {
    vi.spyOn(api, "agentRules").mockRejectedValue(new Error("offline"));
    mount();
    expect(await screen.findByText("Couldn't load the agent rules")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("says when the state after a save could not be loaded, and allows no change until it is", async () => {
    const update = vi.spyOn(api, "updateAgentRule").mockResolvedValue(GLOBAL);
    mount();
    await screen.findByText(GLOBAL.text);
    fireEvent.click(within(screen.getByTestId("rule-r-1")).getByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Change this rule" });
    fireEvent.change(within(dialog).getByLabelText("Rule"), { target: { value: "New text." } });
    const read = vi.spyOn(api, "agentRules").mockRejectedValue(new Error("offline"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save rule" }));

    expect(await screen.findByText("These rules may be out of date")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(update).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("switch", { name: GLOBAL.text })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add rule" })).toBeDisabled();
    // The other tabs with changes too; only the computers stay usable.
    fireEvent.click(screen.getByRole("tab", { name: /Hooks/ }));
    expect(within(await screen.findByTestId("hook-h-1")).getByRole("button", { name: "Edit" })).toBeDisabled();
    fireEvent.click(screen.getByRole("tab", { name: "Rules" }));

    read.mockResolvedValue(overview({ rules: [{ ...GLOBAL, text: "New text.", version: 2 }] }));
    fireEvent.click(screen.getByRole("button", { name: "Load again" }));
    const toggle = await screen.findByRole("switch", { name: "New text." });
    expect(toggle).toBeEnabled();
    expect(screen.queryByText("These rules may be out of date")).toBeNull();
    fireEvent.click(toggle);
    await waitFor(() =>
      expect(update).toHaveBeenLastCalledWith("r-1", expect.objectContaining({ text: "New text.", enabled: false })),
    );
  });

  it("is honest about the apps that read no files", async () => {
    mount("/agent-rules?view=apps");
    const table = await screen.findByRole("table", { name: "How each app gets the rules" });
    const row = (name: string) => within(table).getByText(name).closest("tr")!;
    expect(row("Codex")).toHaveTextContent("by palaia's hook");
    expect(row("ChatGPT")).toHaveTextContent("reads no files on your computer");
  });

  it("shows the rules on their own, the preview and settings with the way to the apps", async () => {
    mount();
    await screen.findByText(GLOBAL.text);
    expect(screen.queryByRole("heading", { name: "Preview" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Settings" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "How each app gets the rules" }));
    expect(await screen.findByRole("heading", { name: "Preview" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Settings" })).toBeInTheDocument();
  });
});

describe("Agent rules accessibility", () => {
  it.each(["rules", "projects", "files", "hooks", "computers", "apps"])(
    "has no serious axe finding on the %s tab",
    async (view) => {
      vi.spyOn(api, "agentRuleDevices").mockResolvedValue([LAPTOP]);
      mount(view === "rules" ? "/agent-rules" : `/agent-rules?view=${view}`);
      await screen.findByRole("tabpanel");
      await waitFor(() => expect(screen.queryByRole("status", { name: /loading/i })).toBeNull());
      const results = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
      const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
      expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`)).toEqual([]);
    },
  );
});
