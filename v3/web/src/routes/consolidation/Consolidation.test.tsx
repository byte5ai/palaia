/**
 * Memories › Consolidation (SPEC-702): the settings, "Run now", and the
 * journal with undo per change and per run — against an api whose answers
 * the test controls.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type {
  ConsolidationChange,
  ConsolidationRun,
  ConsolidationSettings,
  ConsolidationStatus,
  VaultSummary,
} from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { Consolidation, POLL_MS } from "./Consolidation";

const WORK: VaultSummary = { key: "work", purpose: null, path: "/w", writable: true, note_count: 3 };
const HOME: VaultSummary = { key: "home", purpose: null, path: "/h", writable: true, note_count: 1 };

const SETTINGS: ConsolidationSettings = {
  mode: "auto",
  after_import: true,
  schedule: { kind: "daily", time: "03:00", weekday: null },
  include_human_notes: false,
  max_changes_per_run: 50,
  runner: null,
};

function status(overrides: Partial<ConsolidationStatus> = {}, settings: Partial<ConsolidationSettings> = {}) {
  const next: ConsolidationStatus = {
    vault: "work",
    settings: { ...SETTINGS, ...settings },
    answered: (settings.mode ?? SETTINGS.mode) !== "unset",
    running: false,
    model_active: true,
    model_label: "Claude (AI tool on the palaia server)",
    runner_options: [
      { value: null, label: "The model from Settings > Model" },
      { value: "codex", label: "Codex" },
    ],
    paused: null,
    last_run: null,
    ...overrides,
  };
  return next;
}

const COUNTS = {
  merged: 1,
  moved: 1,
  retitled: 0,
  superseded: 0,
  appended: 0,
  rewritten: 0,
  proposals: 0,
  left: 4,
  rejected: 0,
};

function run(overrides: Partial<ConsolidationRun> = {}): ConsolidationRun {
  return {
    id: "r2",
    vault: "work",
    trigger: "manual",
    mode: "auto",
    state: "finished",
    started_at: "2026-12-14T09:30:00Z",
    finished_at: "2026-12-14T09:31:00Z",
    model: "claude",
    summary: "1 merged, 1 moved, 4 left as they were",
    counts: COUNTS,
    error: null,
    changes: [],
    ...overrides,
  };
}

function change(overrides: Partial<ConsolidationChange> = {}): ConsolidationChange {
  return {
    index: 0,
    op: "merge",
    targets: ["notes/rate-limits-old", "notes/rate-limits"],
    reason: "Both describe the same limits",
    summary: "Merged “Rate limits (old)” into “Rate limits”",
    undone: false,
    undone_at: null,
    ...overrides,
  };
}

const CHANGES = [
  change(),
  change({
    index: 1,
    op: "move",
    targets: ["inbox/standup"],
    reason: "It is a meeting note",
    summary: "Moved “Standup” to meetings/",
  }),
];

const NEWER = run();
const OLDER = run({
  id: "r1",
  trigger: "import",
  mode: "suggest",
  started_at: "2026-12-13T09:30:00Z",
  summary: "2 proposals, 3 left as they were",
});

function mount(at = "/memories/consolidation") {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <ToastProvider>
        <Consolidation />
      </ToastProvider>
    </MemoryRouter>,
  );
}

function hub({
  current = status(),
  runs = [NEWER, OLDER],
  vaults = [WORK],
}: { current?: ConsolidationStatus; runs?: ConsolidationRun[]; vaults?: VaultSummary[] } = {}) {
  vi.spyOn(api, "listVaults").mockResolvedValue(vaults);
  const getStatus = vi.spyOn(api, "getConsolidation").mockResolvedValue(current);
  const list = vi.spyOn(api, "listConsolidationRuns").mockResolvedValue(runs);
  const detail = vi
    .spyOn(api, "getConsolidationRun")
    .mockImplementation(async (id) => ({ ...(runs.find((r) => r.id === id) ?? NEWER), changes: CHANGES }));
  return { getStatus, list, detail };
}

function setLanguages(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

beforeEach(() => setLanguages(["en-US"]));

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  delete (navigator as { languages?: unknown }).languages;
});

async function openNewest() {
  const rows = await screen.findAllByRole("listitem");
  const row = rows.find((r) => r.textContent?.includes("1 merged, 1 moved")) as HTMLElement;
  fireEvent.click(within(row).getByRole("button", { name: "Show changes" }));
  await within(row).findByText("Merged “Rate limits (old)” into “Rate limits”");
  return row;
}

describe("Memories › Consolidation: the journal (SPEC-702)", () => {
  it("lists the runs newest first with when, trigger, mode, model, summary and state", async () => {
    hub();
    mount();

    await screen.findByText("Journal");
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("1 merged, 1 moved, 4 left as they were");
    expect(rows[0]).toHaveTextContent("By hand");
    expect(rows[0]).toHaveTextContent("Automatic");
    expect(rows[0]).toHaveTextContent("Model: claude");
    expect(rows[0]).toHaveTextContent("Done");
    expect(rows[1]).toHaveTextContent("2 proposals, 3 left as they were");
    expect(rows[1]).toHaveTextContent("After an import");
    expect(rows[1]).toHaveTextContent("Suggest only");
  });

  it("opens a run to its changes, each with its reason", async () => {
    const calls = hub();
    mount();
    const row = await openNewest();

    expect(calls.detail).toHaveBeenCalledWith("r2");
    expect(within(row).getByText("Moved “Standup” to meetings/")).toBeInTheDocument();
    expect(within(row).getByText(/Why: Both describe the same limits/)).toBeInTheDocument();
    expect(within(row).getByText(/Why: It is a meeting note/)).toBeInTheDocument();
    expect(within(row).getAllByRole("button", { name: "Undo this change" })).toHaveLength(2);
    expect(within(row).getByRole("button", { name: "Undo whole run" })).toBeInTheDocument();
  });

  it("undoes one change through the change's own route and marks it undone", async () => {
    hub();
    const undo = vi.spyOn(api, "undoConsolidationChange").mockResolvedValue(
      run({ changes: [change({ undone: true, undone_at: "2026-12-14T10:00:00Z" }), CHANGES[1]!] }),
    );
    mount();
    const row = await openNewest();

    fireEvent.click(within(row).getAllByRole("button", { name: "Undo this change" })[0]!);

    await waitFor(() => expect(undo).toHaveBeenCalledWith("r2", 0));
    expect(await within(row).findByText(/^Undone /)).toBeInTheDocument();
    expect(within(row).getAllByRole("button", { name: "Undo this change" })).toHaveLength(1);
  });

  it("undoes a whole run through the run's route", async () => {
    hub();
    const undo = vi.spyOn(api, "undoConsolidationRun").mockResolvedValue(
      run({ changes: CHANGES.map((c) => ({ ...c, undone: true, undone_at: "2026-12-14T10:00:00Z" })) }),
    );
    mount();
    const row = await openNewest();

    fireEvent.click(within(row).getByRole("button", { name: "Undo whole run" }));

    await waitFor(() => expect(undo).toHaveBeenCalledWith("r2"));
    await waitFor(() => expect(within(row).getAllByText(/^Undone /)).toHaveLength(2));
    expect(within(row).queryByRole("button", { name: "Undo whole run" })).not.toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Undo this change" })).not.toBeInTheDocument();
  });

  it("shows the hub's sentence when a later change is in the way, and changes nothing", async () => {
    hub();
    const detail = "Can't undo: “Rate limits” was changed again by change 3 of run 20261214-0900.";
    vi.spyOn(api, "undoConsolidationChange").mockRejectedValue(new ApiError("/x", 409, { detail }));
    mount();
    const row = await openNewest();

    fireEvent.click(within(row).getAllByRole("button", { name: "Undo this change" })[0]!);

    expect(await within(row).findByText(detail)).toBeInTheDocument();
    expect(within(row).getByText("That can't be undone yet")).toBeInTheDocument();
    expect(within(row).queryByText(/^Undone /)).not.toBeInTheDocument();
    // The buttons are back, so the person can try something else.
    expect(within(row).getAllByRole("button", { name: "Undo this change" })).toHaveLength(2);
  });

  it("leaves a suggested proposal to Needs review instead of offering an undo", async () => {
    hub({ runs: [OLDER] });
    vi.spyOn(api, "getConsolidationRun").mockResolvedValue(
      run({ id: "r1", mode: "suggest", changes: [change({ op: "proposal", summary: "Merge “A” into “B”" })] }),
    );
    mount();
    const row = (await screen.findAllByRole("listitem"))[0]!;
    fireEvent.click(within(row).getByRole("button", { name: "Show changes" }));

    expect(await within(row).findByText("Merge “A” into “B”")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Undo this change" })).not.toBeInTheDocument();
    expect(within(row).getByText(/Needs review/)).toBeInTheDocument();
  });

  it("says plainly when nothing ran yet", async () => {
    hub({ runs: [] });
    mount();
    expect(await screen.findByText("No runs yet.")).toBeInTheDocument();
  });

  it("follows a running run until it finishes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const running = run({ id: "r3", state: "running", finished_at: null, summary: "" });
    const calls = hub({ current: status({ running: true }), runs: [running, OLDER] });
    mount();

    const first = await screen.findAllByRole("listitem");
    expect(first[0]).toHaveTextContent("Running");
    expect(screen.getByRole("button", { name: "Run now" })).toBeDisabled();
    expect(
      screen.getByText("palaia is tidying up this memory. You see the result below."),
    ).toBeInTheDocument();
    const before = calls.list.mock.calls.length;

    calls.getStatus.mockResolvedValue(status({ running: false }));
    calls.list.mockResolvedValue([run({ id: "r3", summary: "3 merged" }), OLDER]);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS + 100);
    });

    await waitFor(() => expect(screen.getAllByRole("listitem")[0]).toHaveTextContent("3 merged"));
    expect(calls.list.mock.calls.length).toBeGreaterThan(before);
    expect(screen.getAllByRole("listitem")[0]).toHaveTextContent("Done");
    // Finished: it stops asking.
    const after = calls.list.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS * 3);
    });
    expect(calls.list.mock.calls.length).toBe(after);
  });
});

describe("Memories › Consolidation: settings and Run now (SPEC-702)", () => {
  it("starts with nothing chosen on an unanswered memory, and saves the answer with every setting", async () => {
    hub({
      current: status({}, { mode: "unset", after_import: false, schedule: { kind: "off", time: "03:00", weekday: null } }),
      runs: [],
    });
    const save = vi.spyOn(api, "putConsolidation").mockImplementation(async (_vault, settings) =>
      status({}, settings),
    );
    mount();

    const saveButton = await screen.findByRole("button", { name: "Save" });
    expect(screen.getByText(/Not answered yet/)).toBeInTheDocument();
    for (const radio of screen.getAllByRole("radio")) expect(radio).toHaveAttribute("aria-checked", "false");
    expect(saveButton).toBeDisabled();
    expect(screen.getByText("Judged by: Claude (AI tool on the palaia server)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("radio", { name: /Suggest changes for me to approve/ }));
    fireEvent.click(screen.getByLabelText("After every import into this memory"));
    fireEvent.change(screen.getByLabelText("Most changes per run"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText("Model for this memory"), { target: { value: "codex" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("work", {
        mode: "suggest",
        after_import: true,
        schedule: { kind: "off", time: "03:00", weekday: null },
        include_human_notes: false,
        max_changes_per_run: 20,
        runner: "codex",
      }),
    );
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
  });

  it("shows the hub's sentence when a setting is refused", async () => {
    hub();
    vi.spyOn(api, "putConsolidation").mockRejectedValue(
      new ApiError("/x", 400, { detail: "The time must look like 03:00." }),
    );
    mount();

    fireEvent.click(await screen.findByRole("radio", { name: /Suggest changes/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("The time must look like 03:00.")).toBeInTheDocument();
  });

  it("notes a paused state and a missing model", async () => {
    hub({ current: status({ paused: "The monthly spending limit is reached.", model_active: false, model_label: "No model chosen" }) });
    mount();

    expect(await screen.findByText("The monthly spending limit is reached.")).toBeInTheDocument();
    expect(screen.getByText("No model is chosen yet")).toBeInTheDocument();
    expect(screen.getByText("Judged by: No model chosen")).toBeInTheDocument();
  });

  it("disables Run now with the reason while the memory is off, unanswered, or has unsaved changes", async () => {
    hub({ current: status({}, { mode: "off" }) });
    mount();

    const runNow = await screen.findByRole("button", { name: "Run now" });
    expect(runNow).toBeDisabled();
    expect(screen.getByText(/Choose “Suggest changes” or “Tidy up automatically” and save first/)).toBeInTheDocument();
  });

  it("asks for a run, and shows the hub's 409 reason", async () => {
    hub({ current: status() });
    const start = vi
      .spyOn(api, "runConsolidation")
      .mockRejectedValueOnce(new ApiError("/x", 409, { detail: "A run is already going for “work”." }))
      .mockResolvedValue(run({ id: "r9", state: "running", finished_at: null, summary: "" }));
    mount();

    fireEvent.click(await screen.findByRole("button", { name: "Run now" }));
    expect(await screen.findByText("A run is already going for “work”.")).toBeInTheDocument();
    expect(start).toHaveBeenCalledWith("work");

    fireEvent.click(screen.getByRole("button", { name: "Run now" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getAllByRole("listitem")[0]).toHaveTextContent("Running"));
  });

  it("switches memory with the selector", async () => {
    const calls = hub({ vaults: [WORK, HOME] });
    mount();

    fireEvent.change(await screen.findByLabelText("Memory"), { target: { value: "home" } });

    await waitFor(() => expect(calls.getStatus).toHaveBeenCalledWith("home"));
  });

  it("opens on the memory the link names (issue 1221)", async () => {
    const calls = hub({ vaults: [WORK, HOME] });
    mount("/memories/consolidation?memory=home");

    await waitFor(() => expect(calls.getStatus).toHaveBeenCalledWith("home"));
    expect(calls.getStatus).not.toHaveBeenCalledWith("work");
  });

  it("speaks German to a browser that asks for German", async () => {
    setLanguages(["de-DE"]);
    hub();
    mount();

    expect(
      await screen.findByRole("radiogroup", { name: "Soll palaia dieses Gedächtnis aufräumen?" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Automatisch aufräumen/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Jetzt aufräumen" })).toBeInTheDocument();
  });
});
