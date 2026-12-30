import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { ListedNote, TokenInfo, VaultSummary } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { Explorer } from "./Explorer";

const WORK: VaultSummary = {
  key: "work",
  purpose: "Work notes.",
  path: "/x",
  writable: true,
  note_count: 2,
};

const A_TOKEN: TokenInfo = {
  id: "t1",
  name: "Claude Code CLI",
  profile: "default",
  scopes: [],
  created_at: "2026-09-01T00:00:00Z",
  revoked_at: null,
  last_used_at: null,
};

function note(permalink: string, title: string, folder: string): ListedNote {
  return {
    path: `${permalink}.md`,
    permalink,
    title,
    type: "note",
    tags: [],
    folder,
    modified: "2026-09-01",
    status: "",
    capture_id: "",
  };
}

function mount() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <Explorer />
      </ToastProvider>
    </MemoryRouter>,
  );
}

function stubVault(vault: VaultSummary = WORK, notes: ListedNote[] = [note("projects/api", "API Gateway", "projects")]) {
  vi.spyOn(api, "listVaults").mockResolvedValue([vault]);
  vi.spyOn(api, "listNotes").mockResolvedValue(notes);
  vi.spyOn(api, "listTokens").mockResolvedValue([A_TOKEN]);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("links in a note's text (issue 683)", () => {
  it("shows a link by its name and opens the note it leads to; a link to nothing is plain text", async () => {
    stubVault(WORK, [note("projects/api", "API Gateway", "projects"), note("infra/staging", "Staging server", "infra")]);
    const read = vi.spyOn(api, "readNote").mockImplementation(async (_key, permalink) => ({
      ...note(permalink, permalink === "infra/staging" ? "Staging server" : "API Gateway", ""),
      body: permalink === "infra/staging" ? "Runs the RC." : "See also [[Staging server]]. Later: [[Rollback plan]].",
      created: "",
    }));
    vi.spyOn(api, "noteGraph").mockResolvedValue({
      outbound: [],
      inbound: [],
      resolved: [{ target: "Staging server", permalink: "infra/staging", title: "Staging server" }],
    });
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /api gateway/i }));

    const article = await screen.findByRole("article");
    const link = await within(article).findByRole("button", { name: "Staging server" });
    expect(article).toHaveTextContent("See also Staging server. Later: Rollback plan.");
    expect(within(article).queryByRole("button", { name: "Rollback plan" })).not.toBeInTheDocument();

    fireEvent.click(link);
    await waitFor(() => expect(read).toHaveBeenCalledWith("work", "infra/staging"));
  });
});

describe("a link to one note (the command palette)", () => {
  const HOME: VaultSummary = { ...WORK, key: "home", path: "/y" };

  function Jump() {
    const navigate = useNavigate();
    return (
      <button type="button" onClick={() => navigate("/memories?memory=work&note=projects/api")}>
        jump
      </button>
    );
  }

  function stubTwo() {
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK, HOME]);
    vi.spyOn(api, "listNotes").mockImplementation(async (key) =>
      key === "home"
        ? [note("money/tax", "Tax", "money")]
        : [note("projects/api", "API Gateway", "projects"), note("projects/db", "Database", "projects")],
    );
    vi.spyOn(api, "listTokens").mockResolvedValue([A_TOKEN]);
    vi.spyOn(api, "noteGraph").mockResolvedValue({ outbound: [], inbound: [], resolved: [] });
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);
    return vi
      .spyOn(api, "readNote")
      .mockImplementation(async (_key, permalink) => ({ ...note(permalink, permalink, ""), body: "", created: "" }));
  }

  it("opens that memory and that note, not the first memory", async () => {
    const read = stubTwo();
    render(
      <MemoryRouter initialEntries={["/memories?memory=home&note=money/tax"]}>
        <ToastProvider>
          <Explorer />
        </ToastProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("combobox", { name: "Memory" })).toHaveValue("home");
    await waitFor(() => expect(read).toHaveBeenCalledWith("home", "money/tax"));
    expect(await screen.findByRole("heading", { name: "money/tax" })).toBeInTheDocument();
  });

  it("follows the same link again after the reader moved on", async () => {
    stubTwo();
    render(
      <MemoryRouter initialEntries={["/memories?memory=work&note=projects/api"]}>
        <ToastProvider>
          <Jump />
          <Explorer />
        </ToastProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: "projects/api" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
    fireEvent.click(await screen.findByRole("button", { name: "Database" }));
    expect(await screen.findByRole("heading", { name: "projects/db" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "jump" }));

    expect(await screen.findByRole("heading", { name: "projects/api" })).toBeInTheDocument();
  });
});

describe("Memories › Browse: loading, error and empty are different states (report §5.7)", () => {
  it("a failed listing is an error with Try again — never 'No memories yet'", async () => {
    const list = vi
      .spyOn(api, "listVaults")
      .mockRejectedValue(new ApiError("/api/vaults", 500, { detail: "the index is locked" }));

    mount();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load your memories");
    expect(screen.getByText("the index is locked")).toBeInTheDocument();
    expect(screen.queryByText(/no memories yet/i)).not.toBeInTheDocument();

    list.mockResolvedValue([]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No memories yet")).toBeInTheDocument();
  });

  it("an empty list offers to create the first memory, with the hub's name rule", async () => {
    vi.spyOn(api, "listVaults").mockResolvedValue([]);
    const create = vi.spyOn(api, "createVault").mockResolvedValue({ ...WORK, note_count: 0 });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Create memory" }));

    const dialog = screen.getByRole("dialog", { name: "New memory" });
    expect(dialog).toHaveTextContent("Optional");
    const submit = within(dialog).getByRole("button", { name: "Create memory" });
    expect(submit).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Work Notes" } });
    expect(screen.getByLabelText("Name")).toHaveValue("work-notes");

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "work" } });
    fireEvent.change(screen.getByLabelText(/what it's for/i), {
      target: { value: "Projects and decisions" },
    });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({
        key: "work",
        purpose: "Projects and decisions",
        path: undefined,
      }),
    );
  });
});

describe("Memories › Browse", () => {
  it("lists notes waiting to be filed first, as 'To file' (issue 375)", async () => {
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK]);
    vi.spyOn(api, "listNotes").mockResolvedValue([
      note("projects/api", "API Gateway", "projects"),
      note("inbox/2026-09-01-capture", "A fresh capture", "inbox"),
    ]);
    vi.spyOn(api, "listTokens").mockResolvedValue([A_TOKEN]);

    mount();

    const folders = await screen.findByRole("navigation", { name: "Folders" });
    await within(folders).findByText("To file");
    expect(within(folders).getAllByRole("button").map((row) => row.textContent)).toEqual([
      "All notes2",
      "To file1",
      "projects1",
    ]);
    expect(screen.queryByText(/uncurated/i)).not.toBeInTheDocument();
  });

  it("says when a note or its links cannot be loaded instead of a skeleton forever (issue 378)", async () => {
    stubVault();
    vi.spyOn(api, "readNote").mockRejectedValue(
      new ApiError("/api/vaults/work/notes/projects/api", 500, { detail: "the disk is on fire" }),
    );
    vi.spyOn(api, "noteGraph").mockRejectedValue(new Error("offline"));
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /api gateway/i }));

    expect(await screen.findByText("Couldn't load this note.")).toBeInTheDocument();
    expect(screen.getByText("the disk is on fire")).toBeInTheDocument();
    expect(await screen.findByText(/couldn't load the links/i)).toBeInTheDocument();
  });

  it("shows a captured note as its text and three plain facts, without tags or the hash", async () => {
    stubVault();
    vi.spyOn(api, "readNote").mockResolvedValue({
      ...note("projects/api", "API Gateway", "projects"),
      type: "capture",
      body:
        "Changes who to ask\n\n- [entity] Billing service\n- [why] Changes who to ask\n" +
        "- [raw] The payments team owns billing from December.\n- [source] chat\n" +
        "- [capture_hash] e2432368920442cb\n",
      created: "2026-10-20T09:00:00Z",
    });
    vi.spyOn(api, "noteGraph").mockResolvedValue({ outbound: [], inbound: [], resolved: [] });
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /api gateway/i }));

    expect(await screen.findByText("The payments team owns billing from December.")).toBeInTheDocument();
    expect(screen.getByText("About").nextElementSibling).toHaveTextContent("Billing service");
    expect(screen.getByText("Why it was kept").nextElementSibling).toHaveTextContent("Changes who to ask");
    expect(screen.getByText("From").nextElementSibling).toHaveTextContent("chat");
    expect(screen.queryByText(/\[entity\]|\[raw\]|capture_hash|e2432368920442cb/)).not.toBeInTheDocument();
  });

  it("shows history as who saved it and when, with the commit only in the tooltip", async () => {
    stubVault();
    vi.spyOn(api, "readNote").mockResolvedValue({
      ...note("projects/api", "API Gateway", "projects"),
      modified: "2026-10-23T13:35:17Z",
      body: "The gateway routes every request.",
      created: "2026-10-20T09:00:00Z",
    });
    vi.spyOn(api, "noteGraph").mockResolvedValue({ outbound: [], inbound: [], resolved: [] });
    vi.spyOn(api, "noteHistory").mockResolvedValue([
      {
        sha: "93e8393abcdef",
        subject: "-/-/engine: write projects/api",
        author_name: "Claude Code CLI",
        committed_at: "2026-10-23T13:35:17Z",
      },
      {
        sha: "11aa22bb33cc",
        subject: "-/-/dashboard: edit projects/api",
        author_name: "human",
        committed_at: "2026-10-23T14:00:00Z",
      },
    ]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /api gateway/i }));

    const created = await screen.findByText(/^Created by Claude Code CLI · /);
    expect(created).toHaveAttribute("title", expect.stringContaining("93e8393"));
    expect(screen.getByText(/^Edited by you · /)).toBeInTheDocument();
    expect(screen.queryByText(/engine: write/)).not.toBeInTheDocument();
    expect(screen.getByText(/^Updated /)).toHaveAttribute("title");
    expect(screen.queryByText(/2026-10-23T13:35:17Z/)).not.toBeInTheDocument();
  });

  it("shows a generated description as missing, and offers to connect an AI app only when none is", async () => {
    stubVault({ ...WORK, purpose: "palaia vault 'work'." });
    vi.spyOn(api, "listTokens").mockResolvedValue([]);

    mount();

    expect(await screen.findByText("No description yet.")).toBeInTheDocument();
    expect(screen.queryByText("palaia vault 'work'.")).not.toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Connect an AI app" })).toHaveAttribute(
      "href",
      "/apps",
    );
  });

  it("an empty memory says how it fills, with the one step that starts it", async () => {
    stubVault(WORK, []);
    vi.spyOn(api, "listTokens").mockResolvedValue([]);

    mount();

    expect(await screen.findByRole("heading", { name: "No notes in work yet" })).toBeInTheDocument();
    // One filled button, not a second one in the side pane.
    const links = await screen.findAllByRole("link", { name: "Connect an AI app" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveClass("btn--primary");
  });

  it("an empty memory with an AI app connected offers nothing to click", async () => {
    stubVault(WORK, []);

    mount();

    expect(await screen.findByRole("heading", { name: "No notes in work yet" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Connect an AI app" })).not.toBeInTheDocument();
  });

  it("does not suggest connecting an AI app when one is", async () => {
    stubVault();

    mount();

    expect(await screen.findByText("Work notes.")).toBeInTheDocument();
    await waitFor(() => expect(api.listTokens).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: /connect an ai app/i })).not.toBeInTheDocument();
  });
});

describe("Memories › Browse › Advanced: tool names (report §3.7)", () => {
  it("renames a memory's tools and shows what the hub actually saved", async () => {
    stubVault();
    vi.spyOn(api, "listGatewayVaults").mockResolvedValue([
      { key: "work", name: "work", purpose: "", tool_renames: {}, namespace: "work_memory", sanitized: [] },
    ]);
    const update = vi.spyOn(api, "updateGatewayVault").mockResolvedValue({
      key: "work",
      name: "work",
      purpose: "",
      tool_renames: { search: "find_it" },
      namespace: "work_memory",
      sanitized: [{ action: "search", requested: "find it", applied: "find_it" }],
    });

    mount();
    fireEvent.click(await screen.findByText("Advanced: tool names for work"));
    expect(screen.getByText(/apps may ask you to approve renamed tools again/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("New name for search"), { target: { value: "find it" } });
    expect(screen.getByText("work_memory_find_it")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save tool names" }));

    await waitFor(() =>
      expect(update).toHaveBeenCalledWith("work", { tool_renames: { search: "find it" } }),
    );
    expect(await screen.findByText(/isn't a valid tool name, so palaia saved "find_it"/)).toBeInTheDocument();
  });
});

describe("memory search (issue 384)", () => {
  it("searches once typing pauses, with the final text, not once per keystroke", async () => {
    stubVault();
    const search = vi.spyOn(api, "search").mockResolvedValue([]);

    mount();
    const box = await screen.findByLabelText(/search this memory/i);
    fireEvent.change(box, { target: { value: "a" } });
    fireEvent.change(box, { target: { value: "ab" } });
    fireEvent.change(box, { target: { value: "abc" } });

    expect(await screen.findByText("0 results")).toBeInTheDocument();
    expect(search.mock.calls.map((call) => call[1])).toEqual(["abc"]);
    expect(search.mock.calls[0]![2]).toBeInstanceOf(AbortSignal);

    // Clearing the box drops the results at once, with no request.
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.queryByText("0 results")).not.toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 350));
    expect(search).toHaveBeenCalledTimes(1);
  });
});

describe("managing the notes of a large memory", () => {
  const NOTES = [
    ...Array.from({ length: 120 }, (_, i) => ({
      ...note(`imported/app/log/n${i}`, `Log ${i}`, "imported/app/log"),
      modified: `2026-01-01T00:${String(Math.floor(i / 60)).padStart(2, "0")}:${String(i % 60).padStart(2, "0")}Z`,
    })),
    { ...note("imported/app/plan", "Plan", "imported/app"), type: "decision", modified: "2026-05-01T00:00:00Z" },
    { ...note("test", "Test note", ""), modified: "2026-06-01T00:00:00Z" },
  ];

  const titles = () =>
    screen
      .getAllByRole("row")
      .slice(1)
      .map((row) => within(row).getAllByRole("button")[0]!.textContent);

  it("shows nested folders with counts, and only the first hundred notes, newest first", async () => {
    stubVault(WORK, NOTES);
    mount();

    const folders = await screen.findByRole("navigation", { name: "Folders" });
    expect(await within(folders).findByRole("button", { name: /^app/ })).toHaveTextContent("app121");
    expect(titles()).toHaveLength(100);
    expect(titles().slice(0, 3)).toEqual(["Test note", "Plan", "Log 119"]);

    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(titles()).toHaveLength(122);

    fireEvent.click(within(folders).getByRole("button", { name: /^log/ }));
    expect(titles()).not.toContain("Plan");

    fireEvent.click(within(folders).getByRole("button", { name: "Folders in app" }));
    expect(within(folders).queryByRole("button", { name: /^log/ })).not.toBeInTheDocument();
  });

  it("sorts by title in number order, and narrows by type", async () => {
    stubVault(WORK, NOTES);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Title" }));
    expect(titles().slice(0, 3)).toEqual(["Log 0", "Log 1", "Log 2"]);

    fireEvent.change(screen.getByRole("combobox", { name: "Type" }), { target: { value: "decision" } });
    expect(titles()).toEqual(["Plan"]);
  });

  it("deletes every chosen note of the folder after a confirmation, also those not drawn yet", async () => {
    stubVault(WORK, NOTES);
    const remove = vi.spyOn(api, "deleteNotes").mockResolvedValue({ deleted: 120, not_deleted: [] });
    mount();
    const folders = await screen.findByRole("navigation", { name: "Folders" });
    fireEvent.click(await within(folders).findByRole("button", { name: /^log/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    expect(screen.getByText("120 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    const dialog = screen.getByRole("dialog", { name: "Delete 120 notes?" });
    expect(remove).not.toHaveBeenCalled();
    vi.mocked(api.listNotes).mockResolvedValue(NOTES.slice(120));
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(remove).toHaveBeenCalled());
    expect(remove.mock.calls[0]![1]).toHaveLength(120);
    // The folder is gone with its notes: all that is left is listed.
    expect(await screen.findByText("Test note")).toBeInTheDocument();
    expect(titles()).toEqual(["Test note", "Plan"]);
  });

  it("moves an open note to another folder", async () => {
    stubVault(WORK, NOTES);
    vi.spyOn(api, "readNote").mockResolvedValue({ ...NOTES[121]!, body: "Only a test.", created: "" });
    vi.spyOn(api, "noteGraph").mockResolvedValue({ outbound: [], inbound: [], resolved: [] });
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);
    const move = vi.spyOn(api, "moveNotes").mockResolvedValue({ moved: 1, not_moved: [] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Test note" }));
    fireEvent.click(await screen.findByRole("button", { name: "Move" }));
    const dialog = screen.getByRole("dialog", { name: "Move “Test note”" });
    fireEvent.change(within(dialog).getByLabelText("Folder"), { target: { value: "archive/2026" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));
    await waitFor(() => expect(move).toHaveBeenCalledWith("work", ["test"], "archive/2026"));
    expect(await screen.findByText("Note moved.")).toBeInTheDocument();
  });

  it("two files with the same address are chosen, opened and deleted one by one", async () => {
    const copy = { ...note("plan", "Plan (copy)", ""), path: "plan copy.md" };
    stubVault(WORK, [note("plan", "Plan", ""), copy]);
    vi.spyOn(api, "noteGraph").mockResolvedValue({ outbound: [], inbound: [], resolved: [] });
    vi.spyOn(api, "noteHistory").mockResolvedValue([]);
    const read = vi.spyOn(api, "readNote").mockResolvedValue({ ...copy, body: "Copied.", created: "" });
    const remove = vi
      .spyOn(api, "deleteNotes")
      .mockResolvedValue({ deleted: 0, not_deleted: ["plan copy.md"] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Plan (copy)" }));
    await waitFor(() => expect(read).toHaveBeenCalledWith("work", "plan copy.md"));
    fireEvent.click(await screen.findByRole("button", { name: "Back to the list" }));

    fireEvent.click(screen.getByRole("checkbox", { name: "Select Plan (copy)" }));
    expect(screen.getByRole("checkbox", { name: "Select Plan" })).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    const dialog = screen.getByRole("dialog", { name: "Delete “Plan (copy)”?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("work", ["plan copy.md"]));
    expect(await screen.findByText("0 deleted, 1 not: the file cannot be deleted.")).toBeInTheDocument();
  });

  it("a hit found only by its meaning says so", async () => {
    stubVault(WORK, NOTES);
    const hit = { snippet: "", score: 1 };
    vi.spyOn(api, "search").mockResolvedValue([
      { ...hit, permalink: "test", path: "test.md", title: "Test note", matched: ["text", "meaning"] },
      { ...hit, permalink: "imported/app/plan", path: "imported/app/plan.md", title: "Plan", matched: ["meaning"] },
    ]);
    mount();
    fireEvent.change(await screen.findByLabelText("Search this memory"), { target: { value: "test" } });
    expect(await screen.findByText("Similar in meaning · imported/app")).toBeInTheDocument();
    expect(titles()).toEqual(["Test note", "Plan"]);
    expect(screen.getAllByText(/Similar in meaning/)).toHaveLength(1);
  });

  it("empties the memory only once its name is typed", async () => {
    stubVault(WORK, NOTES);
    const reset = vi.spyOn(api, "resetVault").mockResolvedValue({ ...WORK, note_count: 0 });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Empty memory" }));
    const dialog = screen.getByRole("dialog", { name: "Empty the memory work?" });
    const confirm = within(dialog).getByRole("button", { name: "Empty memory" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Type work to confirm"), { target: { value: "work" } });
    vi.mocked(api.listNotes).mockResolvedValue([]);
    fireEvent.click(confirm);
    await waitFor(() => expect(reset).toHaveBeenCalledWith("work", "work"));
    expect(await screen.findByRole("heading", { name: "No notes in work yet" })).toBeInTheDocument();
  });

  it("a read-only memory offers no way to change its notes", async () => {
    stubVault({ ...WORK, writable: false }, NOTES);
    mount();
    expect(await screen.findByRole("button", { name: "Test note" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Empty memory" })).not.toBeInTheDocument();
  });
});
