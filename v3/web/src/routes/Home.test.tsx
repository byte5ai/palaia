import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  AgentView,
  AiToolsMoved,
  AiToolsView,
  InstalledAddon,
  ModelView,
  BackupTargetsResponse,
  FunnelStatus,
  IndexStatus,
  Notices,
  RecentChange,
  SetupStatus,
  TokenInfo,
  VaultSummary,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import type { EventStreamState } from "../lib/events";
import { updatesSignature } from "../lib/addonUpdates";
import { Home } from "./Home";

const RUNNING: EventStreamState = {
  connection: "open",
  health: { status: "ok" },
  healthAt: Date.now(),
  vaultChangeCount: 0,
  lastVaultChange: null,
  recentChanges: [],
  agentActivityCount: 0,
};

const A_VAULT: VaultSummary = {
  key: "work",
  purpose: "Work notes.",
  path: "/x",
  writable: true,
  note_count: 3,
};

const USED_TOKEN: TokenInfo = {
  id: "t1",
  name: "Claude Code CLI",
  profile: "default",
  scopes: ["vault:work:read", "vault:work:write"],
  created_at: new Date().toISOString(),
  last_used_at: new Date().toISOString(),
  revoked_at: null,
};

const NO_FUNNEL: FunnelStatus = {
  hub_started_at: Date.now() / 1000,
  vault_created_at: null,
  client_connected_at: null,
  first_memory_at: null,
  time_to_first_memory_seconds: null,
  time_to_first_memory_display: null,
};

const SETUP = {
  restart_required: false,
  restart_supported: false,
  problems: [],
  problem_pages: {},
  skipped: [],
  consolidation_unanswered: [],
} as unknown as SetupStatus;

function mount(stream: EventStreamState = RUNNING) {
  const router = createMemoryRouter(
    [
      {
        path: "/",
        element: <Outlet context={stream} />,
        children: [{ index: true, element: <Home /> }],
      },
    ],
    { initialEntries: ["/"] },
  );
  return render(
    <ToastProvider>
      <RouterProvider router={router} />
    </ToastProvider>,
  );
}

function mockApi(
  overrides: {
    vaults?: VaultSummary[] | Error;
    tokens?: TokenInfo[];
    inbox?: number;
    funnel?: FunnelStatus;
    backups?: BackupTargetsResponse | Error;
    recent?: RecentChange[];
    setup?: Partial<SetupStatus>;
    moved?: AiToolsMoved | null;
    addons?: InstalledAddon[];
    /** The palaia agents; absent = a server that runs none. */
    agents?: AgentView[];
    /** `GET /api/model`; absent = an older hub that has no such route. */
    model?: Partial<ModelView>;
    /** `GET /api/ai-tools`; absent = the server has no AI tools helper. */
    tools?: AiToolsView;
    /** What the hub has stored as dismissed; dismissals made in the test
     * land here, as they would on the hub (issue #1201). */
    hub?: { dismissed: Notices["dismissed"]; failPut?: boolean };
  } = {},
) {
  vi.spyOn(api, "aiToolsMoved").mockResolvedValue(overrides.moved ?? null);
  vi.spyOn(api, "listInstalledAddons").mockResolvedValue(overrides.addons ?? []);
  if (overrides.agents) {
    vi.spyOn(api, "listAgents").mockResolvedValue(overrides.agents);
  } else {
    vi.spyOn(api, "listAgents").mockRejectedValue(new ApiError("/api/agents", 404, {}));
  }
  if (overrides.model) {
    vi.spyOn(api, "model").mockResolvedValue(overrides.model as ModelView);
  } else {
    vi.spyOn(api, "model").mockRejectedValue(new ApiError("/api/model", 404, {}));
  }
  if (overrides.tools) {
    vi.spyOn(api, "aiTools").mockResolvedValue(overrides.tools);
  } else {
    vi.spyOn(api, "aiTools").mockRejectedValue(new ApiError("/api/ai-tools", 404, {}));
  }
  vi.spyOn(api, "updateSetup").mockImplementation(async (body) => ({
    ...SETUP,
    ...overrides.setup,
    ...(body as Partial<SetupStatus>),
  }));
  const hub = overrides.hub ?? { dismissed: {} };
  vi.spyOn(api, "notices").mockImplementation(async () => ({ dismissed: { ...hub.dismissed } }));
  vi.spyOn(api, "dismissNotice").mockImplementation(async (key, value) => {
    if (hub.failPut) throw new ApiError("/api/notices", 500, {});
    hub.dismissed = { ...hub.dismissed, [key]: value };
    return { dismissed: { ...hub.dismissed } };
  });
  if (overrides.vaults instanceof Error) {
    vi.spyOn(api, "listVaults").mockRejectedValue(overrides.vaults);
  } else {
    vi.spyOn(api, "listVaults").mockResolvedValue(overrides.vaults ?? [A_VAULT]);
  }
  vi.spyOn(api, "inboxStatus").mockResolvedValue({
    count: overrides.inbox ?? 0,
    oldest_capture_id: null,
    oldest_age_seconds: null,
    last_capture_id: null,
    last_captured_at: null,
  });
  vi.spyOn(api, "indexStatus").mockRejectedValue(new Error("not needed"));
  vi.spyOn(api, "listTokens").mockResolvedValue(overrides.tokens ?? [USED_TOKEN]);
  vi.spyOn(api, "funnelStatus").mockResolvedValue(overrides.funnel ?? NO_FUNNEL);
  vi.spyOn(api, "recentActivity").mockResolvedValue(overrides.recent ?? []);
  vi.spyOn(api, "setupStatus").mockResolvedValue({ ...SETUP, ...overrides.setup });
  if (overrides.backups instanceof Error) {
    vi.spyOn(api, "listBackupTargets").mockRejectedValue(overrides.backups);
  } else {
    vi.spyOn(api, "listBackupTargets").mockResolvedValue(
      overrides.backups ?? { targets: [], schedule: null },
    );
  }
}

beforeEach(() => {
  try {
    window.localStorage.clear();
  } catch {
    // ignore
  }
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Overview — the verdict comes first (issue 570)", () => {
  it("says palaia is running and summarises the state in pills", async () => {
    mockApi({ inbox: 1 });
    mount();

    expect(await screen.findByRole("heading", { name: "palaia is running" })).toBeInTheDocument();
    expect(await screen.findByText("1 memory · 3 notes")).toBeInTheDocument();
    expect(screen.getByText("1 AI app connected")).toBeInTheDocument();
    expect(await screen.findByText("1 note to file")).toBeInTheDocument();
    // Connected already: no "connect" call to action competes with the verdict.
    expect(screen.queryByRole("link", { name: "Connect an AI app" })).toBeNull();
  });

  it("points a hub without a memory at setup, as the one primary action", async () => {
    mockApi({ vaults: [] });
    mount();

    expect(await screen.findByRole("heading", { name: "Finish setting up palaia" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue setup" })).toHaveAttribute("href", "/onboarding");
    expect(screen.queryByRole("link", { name: "Connect an AI app" })).toBeNull();
  });

  it("asks for an AI app once a memory exists and none has connected", async () => {
    mockApi({ tokens: [{ ...USED_TOKEN, last_used_at: null }] });
    mount();

    expect(await screen.findByRole("link", { name: "Connect an AI app" })).toHaveAttribute("href", "/apps");
    expect(await screen.findByText("Waiting for first use")).toBeInTheDocument();
  });

  it("says when the AI apps did not load, never that none is connected (#1376)", async () => {
    mockApi();
    vi.spyOn(api, "listTokens")
      .mockRejectedValueOnce(new ApiError("/api/tokens", 503, {}))
      .mockResolvedValue([USED_TOKEN]);
    mount();

    expect(await screen.findByText("Couldn't load your AI apps")).toBeInTheDocument();
    expect(screen.queryByText("No AI app connected yet.")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Connect an AI app" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Claude Code CLI")).toBeInTheDocument();
  });

  it("counts an AI app that signs in, with no access key at all, as connected", async () => {
    // ChatGPT or Claude over cloud access: no key, but the hub saw its
    // first request while its sign-in runs.
    mockApi({ tokens: [], setup: { client_connected: true, sign_in_active: true } });
    mount();

    expect(await screen.findByText("AI app connected")).toBeInTheDocument();
    expect(screen.queryByText("No AI app connected yet")).toBeNull();
    expect(screen.queryByText("No AI app connected yet.")).toBeNull();
    expect(screen.queryByRole("link", { name: "Connect an AI app" })).toBeNull();
    expect(screen.getByText("Apps that sign in")).toBeInTheDocument();
    // Said once, on the row: the card header does not repeat it.
    expect(screen.getAllByText("Connected")).toHaveLength(1);
  });

  it("without sign-in running, a past first request alone is no connection", async () => {
    // The record is kept once ever: a key used then and revoked since.
    mockApi({ tokens: [], setup: { client_connected: true, sign_in_active: false } });
    mount();

    expect(await screen.findByRole("link", { name: "Connect an AI app" })).toBeInTheDocument();
    expect(screen.getByText("No AI app connected yet")).toBeInTheDocument();
  });

  it("does not claim anything while the memories are still loading (issue 378)", () => {
    vi.spyOn(api, "listVaults").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "listTokens").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "setupStatus").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "listBackupTargets").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "recentActivity").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "funnelStatus").mockReturnValue(new Promise(() => {}));
    mount();

    expect(screen.getByRole("heading", { name: "Connecting to palaia…" })).toBeInTheDocument();
    expect(screen.queryByText(/finish setting up/i)).toBeNull();
    expect(screen.queryByRole("link", { name: /continue setup|connect an ai app/i })).toBeNull();
  });

  it("an error is an error, never an empty hub, and Try again asks again", async () => {
    mockApi({ vaults: new ApiError("/api/vaults", 500, { detail: "the index is locked" }) });
    mount();

    expect(await screen.findByRole("heading", { name: "Couldn't load your memories" })).toBeInTheDocument();
    expect(screen.getByText(/the index is locked/)).toBeInTheDocument();
    expect(screen.queryByText(/finish setting up/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.listVaults).toHaveBeenCalledTimes(2));
  });

  it("says when palaia can't be reached, in the sidebar's words", async () => {
    mockApi();
    mount({ ...RUNNING, connection: "reconnecting" });

    expect(await screen.findByRole("heading", { name: "Can't reach palaia" })).toBeInTheDocument();
  });

  it("says palaia needs attention when its health is degraded", async () => {
    mockApi();
    mount({ ...RUNNING, health: { status: "degraded", components: { index: "degraded" } } });

    expect(await screen.findByRole("heading", { name: "palaia needs attention" })).toBeInTheDocument();
  });

  it("shows a due restart with its action", async () => {
    mockApi({ setup: { restart_required: true, restart_supported: true } });
    mount();

    expect(await screen.findByText("Restart palaia to apply your changes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /restart now/i })).toBeInTheDocument();
  });
});

describe("Overview — start-up problems (issue 1058)", () => {
  const GRANT_AGAIN =
    "Some credentials were granted to AI-app connections before palaia told connections " +
    "apart. Fix: open Settings › Credentials and grant them to the connections again.";
  const NO_SIGN_IN = "Sign-in did not start. Fix: restart the hub.";

  it("shows each with a link to the page that fixes it, where there is one", async () => {
    mockApi({
      setup: {
        problems: [GRANT_AGAIN, NO_SIGN_IN],
        problem_pages: { [GRANT_AGAIN]: "/settings/credentials" },
      },
    });
    mount();

    const box = await screen.findByTestId("start-up-problems");
    expect(within(box).getByText(GRANT_AGAIN)).toBeInTheDocument();
    expect(within(box).getByText(NO_SIGN_IN)).toBeInTheDocument();
    const links = within(box).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveTextContent("Open Credentials");
    expect(links[0]).toHaveAttribute("href", "/settings/credentials");
  });

  it("shows nothing when the start went well", async () => {
    mockApi();
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("start-up-problems")).toBeNull();
  });
});

describe("Overview — first saved note (SPEC-504)", () => {
  const CELEBRATING: FunnelStatus = {
    hub_started_at: 1000,
    vault_created_at: 1050,
    client_connected_at: 1100,
    first_memory_at: 1252,
    time_to_first_memory_seconds: 252,
    time_to_first_memory_display: "4m12s",
  };

  it("shows nothing before the first note", async () => {
    mockApi();
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
  });

  it("says how long setup took, in words — dismissed once, gone in every browser", async () => {
    const hub = { dismissed: {} };
    mockApi({ funnel: CELEBRATING, hub });
    const { unmount } = mount();

    const banner = await screen.findByTestId("first-memory-celebration");
    expect(banner).toHaveTextContent("First note saved — setup took 4 min 12 s.");
    expect(banner).not.toHaveTextContent(/\b(hub|vault|funnel|client)\b/i);
    fireEvent.click(within(banner).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
    await waitFor(() => expect(hub.dismissed).toEqual({ "first-memory": "1" }));
    unmount();

    // Another browser: nothing of its own stored, only what the hub keeps.
    window.localStorage.clear();
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
  });
});

describe("Overview — a dismissal this browser kept before (issue #1201)", () => {
  const CELEBRATING: FunnelStatus = {
    hub_started_at: 1000,
    vault_created_at: 1100,
    client_connected_at: 1200,
    first_memory_at: 1252,
    time_to_first_memory_seconds: 252,
    time_to_first_memory_display: "4m12s",
  };

  it("goes to the hub once and leaves this browser", async () => {
    window.localStorage.setItem("palaia.overview.first-note-seen", "1");
    const hub = { dismissed: {} };
    mockApi({ funnel: CELEBRATING, hub });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    await waitFor(() => expect(hub.dismissed).toEqual({ "first-memory": "1" }));
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
    expect(window.localStorage.getItem("palaia.overview.first-note-seen")).toBeNull();
  });

  it("carries the dismissal of the move shown now over an older one the hub holds (issue #1210)", async () => {
    window.localStorage.setItem("palaia.overview.ai-tools-moved-seen", "ubuntu:claude,grok");
    const hub = { dismissed: { "ai-tools-moved": "ubuntu:claude" } };
    mockApi({ moved: { from_user: "ubuntu", tools: ["claude", "grok"] }, hub });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    await waitFor(() =>
      expect(hub.dismissed).toEqual({ "ai-tools-moved": "ubuntu:claude,grok" }),
    );
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
    expect(window.localStorage.getItem("palaia.overview.ai-tools-moved-seen")).toBeNull();
  });

  it("keeps the hub's dismissal when this browser's is of an earlier move", async () => {
    window.localStorage.setItem("palaia.overview.ai-tools-moved-seen", "ubuntu:claude");
    const hub = { dismissed: { "ai-tools-moved": "ubuntu:claude,grok" } };
    mockApi({ moved: { from_user: "ubuntu", tools: ["claude", "grok"] }, hub });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    await waitFor(() =>
      expect(window.localStorage.getItem("palaia.overview.ai-tools-moved-seen")).toBeNull(),
    );
    expect(hub.dismissed).toEqual({ "ai-tools-moved": "ubuntu:claude,grok" });
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
  });

  it("keeps a second notice hidden while its own dismissal is on its way (issue #1210)", async () => {
    const hub = { dismissed: {} as Notices["dismissed"] };
    mockApi({ funnel: CELEBRATING, moved: { from_user: "ubuntu", tools: ["claude"] }, hub });
    // The first PUT answers at once; the second only when the test lets it.
    let releaseSecond: () => void = () => {};
    vi.spyOn(api, "dismissNotice").mockImplementation(async (key, value) => {
      if (key === "first-memory") {
        await new Promise<void>((resolve) => {
          releaseSecond = resolve;
        });
      }
      hub.dismissed = { ...hub.dismissed, [key]: value };
      return { dismissed: { ...hub.dismissed } };
    });
    mount();
    const moved = await screen.findByTestId("ai-tools-moved");
    const banner = await screen.findByTestId("first-memory-celebration");
    fireEvent.click(within(banner).getByRole("button", { name: "Dismiss" }));
    fireEvent.click(within(moved).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(hub.dismissed["ai-tools-moved"]).toBe("ubuntu:claude"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
    releaseSecond();
    await waitFor(() => expect(hub.dismissed["first-memory"]).toBe("1"));
    expect(screen.queryByTestId("first-memory-celebration")).toBeNull();
  });

  it("brings the notice back and says so when the hub could not store it", async () => {
    mockApi({ funnel: CELEBRATING, hub: { dismissed: {}, failPut: true } });
    mount();
    const banner = await screen.findByTestId("first-memory-celebration");
    fireEvent.click(within(banner).getByRole("button", { name: "Dismiss" }));
    expect(await screen.findByText("Couldn't hide that notice. Try again.")).toBeInTheDocument();
    expect(screen.getByTestId("first-memory-celebration")).toBeInTheDocument();
  });
});

describe("Overview — AI tools a move left to sign in to (issue 826)", () => {
  const MOVED: AiToolsMoved = { from_user: "ubuntu", tools: ["claude", "grok"] };

  it("says nothing when nothing moved", async () => {
    mockApi();
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
  });

  it("names the tools, leads to Settings › AI tools, and is dismissed for good", async () => {
    const hub = { dismissed: {} };
    mockApi({ moved: MOVED, hub });
    const { unmount } = mount();

    const note = await screen.findByTestId("ai-tools-moved");
    expect(note).toHaveTextContent("Sign in to your AI tools again");
    expect(note).toHaveTextContent(
      "Since this server was secured, palaia runs the AI tools as its own user, no longer as ubuntu. " +
        "Their sign-ins stayed with ubuntu. Check Claude Code and Grok Build under Settings › AI tools, " +
        "and install or sign in again where it asks.",
    );
    expect(note).not.toHaveTextContent(/\b(hub|vault|token|client|helper)\b/i);
    expect(within(note).getByRole("link", { name: "Open AI tools" })).toHaveAttribute(
      "href",
      "/settings/ai-tools",
    );
    fireEvent.click(within(note).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
    await waitFor(() =>
      expect(hub.dismissed).toEqual({ "ai-tools-moved": "ubuntu:claude,grok" }),
    );
    unmount();

    window.localStorage.clear();
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("ai-tools-moved")).toBeNull();
  });

  it("shows a later move again after an earlier one was dismissed", async () => {
    mockApi({ moved: MOVED, hub: { dismissed: { "ai-tools-moved": "ubuntu:claude" } } });
    mount();
    expect(await screen.findByTestId("ai-tools-moved")).toBeInTheDocument();
  });
});

describe("Overview — backup is a row, not an explanation (issue 571)", () => {
  it("without dashboard sign-in it says what to do and links to Backups", async () => {
    mockApi({ backups: new ApiError("/api/backup/targets", 403, {}) });
    mount();

    expect(await screen.findByText("Turn on dashboard sign-in to download backups.")).toBeInTheDocument();
    expect(screen.getByText("Needs sign-in")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Backups" })).toHaveAttribute("href", "/settings/backups");
    expect(screen.queryByText(/this file can act as your hub/i)).toBeNull();
    expect(screen.queryByText(/downloads one file with everything/i)).toBeNull();
  });

  it("shows when the last automatic backup ran", async () => {
    mockApi({
      backups: {
        schedule: null,
        targets: [
          {
            name: "usb",
            kind: "local_dir",
            destination: "/mnt/usb",
            carries_full_archive: true,
            secret_safe: false,
            running: false,
            last_run: {
              finished_at: Date.now() / 1000 - 7200,
              ok: true,
              trigger: "schedule",
              artifact: "a.tar.gz",
              bytes_written: 10,
              pruned: 0,
              duration_seconds: 1,
              reason: null,
            },
          },
        ],
      },
    });
    mount();

    expect(await screen.findByText("Last backup 2 h ago.")).toBeInTheDocument();
    expect(screen.getByText("Backed up")).toBeInTheDocument();
  });
});

describe("Overview — the activity feed", () => {
  it("names what changed before the page was opened, in words", async () => {
    mockApi({
      recent: [
        {
          vault: "work",
          permalink: "projects/website/release-process",
          title: "Release process",
          modified: new Date(Date.now() - 5 * 60_000).toISOString(),
          actor: "Claude Code CLI",
        } as RecentChange,
      ],
    });
    mount();

    const feed = await screen.findByRole("list", { name: "Recent activity" });
    // The app that saved it leads the line.
    expect(feed).toHaveTextContent("Claude Code CLI saved Release process");
    expect(feed).toHaveTextContent("work · 5 min ago");
    expect(feed).not.toHaveTextContent("projects/website");
  });

  it("says plainly when nothing has happened yet", async () => {
    mockApi();
    mount();
    expect(await screen.findByText("No activity yet. New and changed notes appear here.")).toBeInTheDocument();
  });
});

describe("Overview — search works while the search index is built (issue 612)", () => {
  function indexStatus(ready: number, pending: number, notes = 2): IndexStatus {
    return {
      vault: "work",
      schema_version: 1,
      notes,
      observations: 0,
      relations: 0,
      unresolved_relations: 0,
      embeds: {
        enabled: true,
        available: true,
        model: "m",
        dim: 384,
        total: ready + pending,
        ready,
        pending,
        failed: 0,
        reason: "",
      },
      embed_progress_percent: 0,
      embed_summary: "",
    };
  }

  afterEach(() => {
    vi.useRealTimers();
  });

  it("says search already works and counts the index in percent, not notes", async () => {
    // The backlog counts search-index parts, not notes: 5 parts for 2 notes.
    mockApi();
    vi.spyOn(api, "indexStatus").mockResolvedValue(indexStatus(0, 5, 2));
    mount();

    const pill = await screen.findByText("Search works · search index 0% built");
    expect(pill).toHaveAttribute("title", expect.stringMatching(/^Your 2 notes can be found by their words now/));
    expect(document.body.textContent).not.toMatch(/notes ready/);
  });

  it("follows the index as it is built and stops asking once it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    mockApi();
    const calls = vi
      .spyOn(api, "indexStatus")
      .mockResolvedValueOnce(indexStatus(0, 4))
      .mockResolvedValueOnce(indexStatus(2, 2))
      .mockResolvedValue(indexStatus(4, 0));
    mount();

    expect(await screen.findByText("Search works · search index 0% built")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(3_000);
    expect(await screen.findByText("Search works · search index 50% built")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(5_000);
    await waitFor(() => expect(screen.queryByText(/search index/i)).toBeNull());
    const asked = calls.mock.calls.length;
    await vi.advanceTimersByTimeAsync(120_000);
    expect(calls.mock.calls.length).toBe(asked);
  });
});

describe("Overview copy — no in-house words (system.md §3)", () => {
  it("never says vault, token, client or hub on a running palaia", async () => {
    mockApi({ inbox: 2 });
    mount();
    await screen.findByText("2 notes to file");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/\b(vaults?|tokens?|clients?|hub)\b/i);
  });
});

describe("Overview — no answer at all is 'can't reach', not an error answer", () => {
  it("says Can't reach palaia when the memory list gets no response", async () => {
    mockApi({ vaults: new TypeError("Failed to fetch") });
    mount();

    expect(await screen.findByRole("heading", { name: "Can't reach palaia" })).toBeInTheDocument();
    expect(screen.queryByText(/answered with an error/i)).toBeNull();
  });
});

describe("Overview — no empty feed when palaia can't be read", () => {
  it("hides the activity feed behind an error instead of saying nothing happened", async () => {
    mockApi({ vaults: new ApiError("/api/vaults", 500, {}) });
    mount();
    await screen.findByRole("heading", { name: "Couldn't load your memories" });
    expect(screen.queryByText(/no activity yet/i)).toBeNull();
  });
});

describe("Overview — add-on updates (issue #1215)", () => {
  function addon(key: string, name: string, update: boolean, ref = "v2"): InstalledAddon {
    return {
      upstream_key: key,
      entry_id: key,
      name,
      kind: "container",
      provenance: "curated",
      installed_ref: "v1",
      current_ref: ref,
      update_available: update,
      up: true,
      status: "running",
      profiles: [],
      installed_at: 0,
      screen: false,
      settings: {},
    } as InstalledAddon;
  }

  it("names the add-ons with an update and leads to the Add-ons page", async () => {
    mockApi({
      addons: [addon("browser", "Browser", true), addon("files", "Files", false)],
    });
    mount();
    const notice = await screen.findByTestId("addon-updates");
    expect(notice).toHaveTextContent("An update for an add-on is ready");
    expect(notice).toHaveTextContent("New version available: Browser.");
    expect(notice).not.toHaveTextContent("Files");
    expect(within(notice).getByRole("link", { name: "Open add-ons" })).toHaveAttribute(
      "href",
      "/add-ons",
    );
  });

  it("shows nothing when every add-on is current", async () => {
    mockApi({ addons: [addon("browser", "Browser", false)] });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("addon-updates")).toBeNull();
  });

  it("stays hidden for these versions once dismissed, and returns for a newer one", async () => {
    const hub = { dismissed: {} as Record<string, string> };
    mockApi({ addons: [addon("browser", "Browser", true, "v2")], hub });
    const { unmount } = mount();
    const notice = await screen.findByTestId("addon-updates");
    fireEvent.click(within(notice).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("addon-updates")).toBeNull();
    await waitFor(() => expect(hub.dismissed["addon-updates"]).toBeDefined());
    unmount();

    mockApi({ addons: [addon("browser", "Browser", true, "v2")], hub });
    const again = mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("addon-updates")).toBeNull();
    again.unmount();

    mockApi({ addons: [addon("browser", "Browser", true, "v3")], hub });
    mount();
    expect(await screen.findByTestId("addon-updates")).toBeInTheDocument();
  });

  it("keeps its signature short whatever the number of add-ons", () => {
    const many = Array.from({ length: 50 }, (_, i) =>
      addon(`a-very-long-upstream-key-${i}`, `A${i}`, true, `sha256:${"f".repeat(64)}`),
    );
    expect(updatesSignature(many).length).toBeLessThanOrEqual(200);
    expect(updatesSignature(many)).toBe(updatesSignature([...many].reverse()));
  });
});

describe("Overview — tidying up was never set up (issue 1221)", () => {
  it("says palaia does not tidy up yet, leads to the model, and takes no for an answer", async () => {
    mockApi({ model: { choice: "none" } });
    mount();
    const notice = await screen.findByTestId("tidy-up-model");
    expect(notice).toHaveTextContent("palaia does not tidy up your memory yet");
    expect(notice).toHaveTextContent("Claude, ChatGPT (Codex), Google (Antigravity) or Grok");
    expect(within(notice).getByRole("link", { name: "Set up" })).toHaveAttribute(
      "href",
      "/tidy-up",
    );
    fireEvent.click(within(notice).getByRole("button", { name: "Don't tidy up" }));
    await waitFor(() => expect(screen.queryByTestId("tidy-up-model")).toBeNull());
    expect(api.updateSetup).toHaveBeenCalledWith({ skipped: ["model"] });
  });

  it("stays away once the model step was answered with no model", async () => {
    mockApi({ model: { choice: "none" }, setup: { skipped: ["model"] } });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("tidy-up-model")).toBeNull();
  });

  it("with a model, asks when to tidy up the memories nobody answered for", async () => {
    mockApi({
      model: { choice: "tool", tool: "claude" },
      setup: { consolidation_unanswered: ["work"] },
    });
    mount();
    const notice = await screen.findByTestId("tidy-up-when");
    expect(notice).toHaveTextContent("Nobody has chosen yet whether and when palaia tidies up work.");
    expect(within(notice).getByRole("link", { name: "Choose" })).toHaveAttribute(
      "href",
      "/tidy-up?step=when",
    );
    expect(screen.queryByTestId("tidy-up-model")).toBeNull();
  });

  it("does not ask about a memory palaia can only read", async () => {
    mockApi({
      model: { choice: "tool", tool: "claude" },
      vaults: [A_VAULT, { ...A_VAULT, key: "shared", writable: false }],
      setup: { consolidation_unanswered: ["shared"] },
    });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    expect(screen.queryByTestId("tidy-up-when")).toBeNull();
  });

  it("counts a runner set on the server as a model", async () => {
    mockApi({
      model: { choice: "none", curator_active: true },
      setup: { consolidation_unanswered: ["work"] },
    });
    mount();
    await screen.findByTestId("tidy-up-when");
    expect(screen.queryByTestId("tidy-up-model")).toBeNull();
  });

  it("warns when the chosen AI tool is signed out, and leads to fixing it", async () => {
    mockApi({
      model: { choice: "tool", tool: "claude" },
      tools: {
        available: true,
        tools: [{ tool: "claude", label: "Claude Code", state: "signed_out" }],
      } as unknown as AiToolsView,
      setup: { consolidation_unanswered: ["work"] },
    });
    mount();
    const notice = await screen.findByTestId("tidy-up-broken");
    expect(notice).toHaveTextContent("palaia can't tidy up right now");
    expect(notice).toHaveTextContent("Claude Code is signed out on the palaia server");
    expect(within(notice).getByRole("link", { name: "Fix" })).toHaveAttribute(
      "href",
      "/tidy-up?step=model",
    );
    expect(screen.queryByTestId("tidy-up-when")).toBeNull();
  });

  it("asks the AI tools again while the chosen one is checked, and warns once it has a verdict (issue 1225)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const view = (state: string) =>
      ({ available: true, tools: [{ tool: "claude", label: "Claude Code", state }] }) as unknown as AiToolsView;
    mockApi({
      model: { choice: "tool", tool: "claude" },
      tools: view("checking"),
      setup: { consolidation_unanswered: ["work"] },
    });
    vi.spyOn(api, "aiTools")
      .mockResolvedValueOnce(view("checking"))
      .mockResolvedValue(view("signed_out"));
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    await waitFor(() => expect(api.aiTools).toHaveBeenCalledTimes(1));
    // No verdict yet: neither the "when" note nor a warning on a guess.
    expect(screen.queryByTestId("tidy-up-when")).toBeNull();
    expect(screen.queryByTestId("tidy-up-broken")).toBeNull();
    await vi.advanceTimersByTimeAsync(5_000);
    expect(await screen.findByTestId("tidy-up-broken")).toHaveTextContent(
      "Claude Code is signed out on the palaia server",
    );
    expect(screen.queryByTestId("tidy-up-when")).toBeNull();
  });

  it("warns when the API key reached its monthly limit", async () => {
    mockApi({
      model: { choice: "api", usage: { limit_reached: true } as ModelView["usage"] },
    });
    mount();
    const notice = await screen.findByTestId("tidy-up-broken");
    expect(notice).toHaveTextContent("The API key reached its monthly limit");
  });

  it("says nothing while the chosen AI tool works and every memory is answered", async () => {
    mockApi({
      model: { choice: "tool", tool: "claude" },
      tools: {
        available: true,
        tools: [{ tool: "claude", label: "Claude Code", state: "signed_in" }],
      } as unknown as AiToolsView,
    });
    mount();
    await screen.findByRole("heading", { name: "palaia is running" });
    await waitFor(() => expect(api.aiTools).toHaveBeenCalled());
    expect(screen.queryByTestId("tidy-up-broken")).toBeNull();
    expect(screen.queryByTestId("tidy-up-when")).toBeNull();
    expect(screen.queryByTestId("tidy-up-model")).toBeNull();
  });
});

describe("Overview — a palaia agent keeps failing (issue 1288)", () => {
  const agent = (name: string, failing: boolean) => ({ agent: { name }, failing }) as AgentView;

  /** The shell, with a button that stands for a run that just ended. */
  function LiveShell() {
    const [runs, setRuns] = useState(0);
    return (
      <>
        <button type="button" onClick={() => setRuns((n) => n + 1)}>
          run ended
        </button>
        <Outlet context={{ ...RUNNING, agentRunCount: runs }} />
      </>
    );
  }

  it("names the agent, says where to look, and goes away with the run that succeeds", async () => {
    mockApi({ agents: [agent("page-watch", true), agent("daily-digest", false)] });
    const router = createMemoryRouter([
      { path: "/", element: <LiveShell />, children: [{ index: true, element: <Home /> }] },
    ]);
    render(
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>,
    );

    const notice = await screen.findByTestId("agents-failing");
    expect(notice).toHaveTextContent("The agent page-watch keeps failing");
    expect(notice).not.toHaveTextContent("daily-digest");
    expect(within(notice).getByRole("link", { name: "Open agents" })).toHaveAttribute("href", "/agents");

    vi.spyOn(api, "listAgents").mockResolvedValue([agent("page-watch", false)]);
    fireEvent.click(screen.getByRole("button", { name: "run ended" }));
    await waitFor(() => expect(screen.queryByTestId("agents-failing")).toBeNull());
  });

  it("says how much memory the server has left, and warns when it is little", async () => {
    mockApi();
    const GB = 1024 ** 3;
    const use = vi
      .spyOn(api, "memoryUse")
      .mockResolvedValue({ server: { total: 8 * GB, available: 5.2 * GB, low: false }, addons: null });
    const { unmount } = mount();
    expect(await screen.findByText("5.2 GB of 8 GB RAM free")).toBeInTheDocument();
    expect(screen.queryByTestId("memory-low")).toBeNull();
    unmount();

    use.mockResolvedValue({ server: { total: 8 * GB, available: 0.5 * GB, low: true }, addons: null });
    mount();
    const notice = await screen.findByTestId("memory-low");
    expect(notice).toHaveTextContent("512 MB of 8 GB are free.");
    expect(within(notice).getByRole("link", { name: "Open add-ons" })).toHaveAttribute(
      "href",
      "/add-ons",
    );
  });

  it("shows the free disk space and warns when hardly any is left", async () => {
    mockApi();
    const GB = 1024 ** 3;
    const use = vi.spyOn(api, "memoryUse").mockResolvedValue({
      server: null,
      disk: { total: 40 * GB, free: 21.5 * GB, low: false },
      addons: null,
    });
    const { unmount } = mount();
    expect(await screen.findByText("21.5 GB of 40 GB disk space free")).toBeInTheDocument();
    expect(screen.queryByTestId("disk-low")).toBeNull();
    unmount();

    use.mockResolvedValue({
      server: null,
      disk: { total: 40 * GB, free: 0.5 * GB, low: true },
      addons: null,
    });
    mount();
    expect(await screen.findByTestId("disk-low")).toHaveTextContent("512 MB of 40 GB are free.");
  });

  it("names every one of them when several do", async () => {
    mockApi({ agents: [agent("page-watch", true), agent("daily-digest", true)] });
    mount();
    const notice = await screen.findByTestId("agents-failing");
    expect(notice).toHaveTextContent("2 agents keep failing");
    expect(notice).toHaveTextContent("page-watch and daily-digest");
  });
});
