import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  ConsolidationMode,
  ConsolidationStatus,
  GatewayUpstream,
  ImportJob,
  ImportReport,
  ImportSources,
  LiveServer,
  UpstreamSignInOptions,
  VaultSummary,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { BrowserLocaleProvider } from "../lib/LocaleProvider";
import { ImportMemories } from "./ImportMemories";

const WORK: VaultSummary = { key: "work", purpose: "Work.", path: "/w", writable: true, note_count: 3 };
const ARCHIVE: VaultSummary = { key: "old", purpose: null, path: "/o", writable: false, note_count: 9 };
const NOTES: VaultSummary = { key: "notes", purpose: null, path: "/n", writable: true, note_count: 0 };

const SOURCES: ImportSources = {
  sources: [
    { name: "v2", label: "palaia v2" },
    { name: "basic-memory", label: "basic-memory" },
  ],
  max_upload_bytes: 8 * 1024 * 1024 * 1024,
  chunk_bytes: 2,
};

const FILE = new File(["PK345"], "export.zip", { type: "application/zip" });

function job(overrides: Partial<ImportJob> = {}): ImportJob {
  return {
    id: "j1",
    vault: "notes",
    source: "auto",
    transport: "upload",
    origin: "export.zip",
    state: "open",
    upload_name: "export.zip",
    upload_size: FILE.size,
    upload_received: 0,
    upload_last_modified: FILE.lastModified,
    staged: false,
    staged_all: false,
    staged_files: 0,
    done: 0,
    total: 0,
    detected_source: null,
    preview_counts: null,
    counts: null,
    error: null,
    candidates: null,
    resumed: 0,
    created_at: "2026-12-11T10:00:00Z",
    finished_at: null,
    ...overrides,
  };
}

const COUNTS = { created: 2, already_imported: 1, not_written: 1, unmappable: 1, total: 5 };

function report(overrides: Partial<ImportReport> = {}): ImportReport {
  return {
    source: "v2",
    source_path: "export.zip",
    vault: "notes",
    detected: true,
    dry_run: true,
    created: 2,
    already_imported: 1,
    unmappable: 1,
    total: 5,
    items: [
      { source_path: "hot/a.md", permalink: "imported/v2/notes/a-aaa", destination: "note", outcome: "created", detail: "", commit: null },
      { source_path: "warm/t.md", permalink: "inbox/v2-task-bbb", destination: "capture", outcome: "created", detail: "", commit: null },
      { source_path: "hot/b.md", permalink: "imported/v2/notes/b-ccc", destination: "note", outcome: "already-imported", detail: "", commit: null },
      { source_path: "hot/c.md", permalink: "imported/v2/notes/c-ddd", destination: "note", outcome: "skipped", detail: "maps to the same permalink as 'hot/a.md'", commit: null },
    ],
    skipped: [{ source_path: "palaia.db", reason: "non-markdown attachment" }],
    ...overrides,
  };
}

function setLanguages(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

function mount() {
  return render(
    <ToastProvider>
      <MemoryRouter>
        <ImportMemories />
      </MemoryRouter>
    </ToastProvider>,
    { wrapper: BrowserLocaleProvider },
  );
}

function pick(file: File) {
  fireEvent.change(screen.getByLabelText(/export file|exportdatei/i), {
    target: { files: [file] },
  });
}

function tidying(mode: ConsolidationMode): ConsolidationStatus {
  return {
    vault: "notes",
    settings: {
      mode,
      after_import: false,
      schedule: { kind: "off", time: "03:00", weekday: null },
      include_human_notes: false,
      max_changes_per_run: 50,
      runner: null,
    },
    answered: mode !== "unset",
    running: false,
    model_active: true,
    model_label: "Anthropic API",
    runner_options: [{ value: null, label: "The model from Settings > Model" }],
    paused: null,
    last_run: null,
  };
}

/** The hub as the screen sees it: chunks arrive in order, the preview and
 * the import end at the next poll. `mode` is what the memory's tidy-up
 * setting stands at (SPEC-702). */
function hub(jobs: ImportJob[] = [], mode: ConsolidationMode = "auto") {
  vi.spyOn(api, "getConsolidation").mockResolvedValue(tidying(mode));
  vi.spyOn(api, "listVaults").mockResolvedValue([ARCHIVE, NOTES, WORK]);
  vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
  vi.spyOn(api, "importJobs").mockResolvedValue(jobs);
  let current = job();
  const create = vi.spyOn(api, "createImportJob").mockImplementation(async () => current);
  const chunks: number[] = [];
  vi.spyOn(api, "uploadImportChunk").mockImplementation(async (_id, offset, chunk) => {
    chunks.push(offset);
    current = { ...current, upload_received: offset + chunk.size };
    return current;
  });
  const preview = vi.spyOn(api, "previewImportJob").mockImplementation(async () => {
    current = { ...current, state: "previewing", staged: true, staged_all: true };
    return current;
  });
  const start = vi.spyOn(api, "startImportJob").mockImplementation(async () => {
    current = { ...current, state: "running", done: 1, total: 2 };
    return current;
  });
  vi.spyOn(api, "importJob").mockImplementation(async () => {
    if (current.state === "previewing") current = { ...current, state: "open", preview_counts: COUNTS };
    else if (current.state === "running") current = { ...current, state: "done", counts: COUNTS };
    return current;
  });
  vi.spyOn(api, "importJobReport").mockImplementation(async (_id, kind) =>
    report({ dry_run: kind === "preview" }),
  );
  const cancel = vi.spyOn(api, "cancelImportJob").mockImplementation(async (id) => ({
    ...current,
    id,
    state: "cancelled",
  }));
  return { create, chunks, preview, start, cancel };
}

/** What the hub holds of an upload: the chunks of `bytes` up to `received`,
 * each with its CRC-32 (`zlib.crc32` of b"PK" is 443340723). */
function held(chunks: { offset: number; length: number; crc32: number }[]) {
  const received = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  return vi.spyOn(api, "importJobUpload").mockResolvedValue({ received, chunks });
}

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
  delete (navigator as { languages?: unknown }).languages;
});

describe("Memories › Import (issue 739, 782)", () => {
  it("uploads in chunks, shows the preview, and imports as a job of the hub", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    mount();

    await screen.findByRole("option", { name: "notes" });
    expect(screen.queryByRole("option", { name: "old" })).toBeNull(); // read-only
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    const card = await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.create).toHaveBeenCalledWith("notes", {
      source: "auto",
      filename: "export.zip",
      size: FILE.size,
      last_modified: FILE.lastModified,
    });
    expect(calls.chunks).toEqual([0, 2, 4]);
    const preview = card.closest(".card") as HTMLElement;
    expect(within(preview).getByText("palaia.db")).toBeTruthy();
    expect(within(preview).getByText("maps to the same permalink as 'hot/a.md'")).toBeTruthy();

    // The memory's own setting is preselected; the answer travels with the start.
    expect(screen.getByRole("radio", { name: /Tidy up automatically/ })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Import 2 items" }));
    expect(await screen.findByText(/palaia imports on its own/)).toBeTruthy();
    expect(calls.start).toHaveBeenCalledWith("j1", "auto");
    expect(
      await screen.findByText("2 items imported into “notes”", {}, { timeout: 3000 }),
    ).toBeTruthy();
    // The apply's report is fetched once the job is done.
    expect(await screen.findByText("What the import did")).toBeTruthy();
  });

  it("keeps Import disabled until after-import tidying is answered, then sends the answer (SPEC-702)", async () => {
    setLanguages(["en-US"]);
    const calls = hub([], "unset");
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });

    const group = screen.getByRole("radiogroup", { name: "After this import, should palaia tidy up?" });
    const radios = within(group).getAllByRole("radio");
    // Nothing is chosen for the person, and the answer says it becomes the standing setting.
    expect(radios.every((radio) => radio.getAttribute("aria-checked") === "false")).toBe(true);
    expect(screen.getByText(/also becomes this memory's standing setting/)).toBeTruthy();
    const importButton = screen.getByRole("button", { name: "Import 2 items" });
    expect(importButton).toBeDisabled();
    fireEvent.click(importButton);
    expect(calls.start).not.toHaveBeenCalled();

    fireEvent.click(within(group).getByRole("radio", { name: /Suggest changes for me to approve/ }));
    expect(importButton).toBeEnabled();
    fireEvent.click(importButton);
    await waitFor(() => expect(calls.start).toHaveBeenCalledWith("j1", "suggest"));
  });

  it("does not repeat the standing-setting line once the memory has an answer, and 'Don't tidy up' is an answer", async () => {
    setLanguages(["en-US"]);
    const calls = hub([], "suggest");
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });

    expect(screen.queryByText(/standing setting/)).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: /Don't tidy up/ }));
    fireEvent.click(screen.getByRole("button", { name: "Import 2 items" }));
    await waitFor(() => expect(calls.start).toHaveBeenCalledWith("j1", "off"));
  });

  it("asks nothing on a hub that does not know consolidation", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    vi.spyOn(api, "getConsolidation").mockRejectedValue(new ApiError("/x", 404, { detail: "Not Found" }));
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });

    expect(screen.queryByRole("radiogroup")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Import 2 items" }));
    await waitFor(() => expect(calls.start).toHaveBeenCalledWith("j1", undefined));
  });

  it("shows an import started earlier when the page is opened again", async () => {
    setLanguages(["en-US"]);
    hub([job({ state: "running", staged: true, done: 400, total: 1000, upload_received: FILE.size })]);
    vi.spyOn(api, "importJob").mockResolvedValue(
      job({ state: "running", done: 600, total: 1000, upload_received: FILE.size }),
    );
    mount();

    expect(await screen.findByText("Importing into “notes”")).toBeTruthy();
    expect(screen.getByText(/400 of 1000/)).toBeTruthy();
    expect(await screen.findByText(/600 of 1000/, {}, { timeout: 3000 })).toBeTruthy();
  });

  it("continues a cut-off upload from where the hub says it stands", async () => {
    setLanguages(["en-US"]);
    const calls = hub([job({ upload_received: 2 })]);
    held([{ offset: 0, length: 2, crc32: 443340723 }]);
    mount();

    expect(await screen.findByText("An upload was cut off")).toBeTruthy();
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.create).not.toHaveBeenCalled();
    expect(calls.chunks).toEqual([2, 4]);
  });

  it.each([
    ["other bytes", FILE.lastModified, 1],
    ["another modification date", FILE.lastModified + 1000, 443340723],
  ])(
    "starts over instead of continuing a cut-off upload of a file with %s (issues 921, 957)",
    async (_what, modified, crc) => {
      setLanguages(["en-US"]);
      const cut = job({ id: "cut", upload_received: 2, upload_last_modified: modified });
      const calls = hub([cut]);
      held([{ offset: 0, length: 2, crc32: crc }]);
      // This tab started the cut-off upload before a reload (issue 1049).
      window.sessionStorage.setItem("palaia.import.ownJobs", JSON.stringify(["cut"]));
      mount();

      expect(await screen.findByText("An upload was cut off")).toBeTruthy();
      pick(FILE);
      fireEvent.click(screen.getByRole("button", { name: "Check" }));

      await screen.findByText("What an import would do", {}, { timeout: 3000 });
      expect(calls.create).toHaveBeenCalledTimes(1);
      expect(calls.chunks).toEqual([0, 2, 4]);
      expect(calls.cancel).toHaveBeenCalledWith("cut");
    },
  );

  it("creates one job for two quick clicks and reuses its upload when checked again (issue 923)", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    held([
      { offset: 0, length: 2, crc32: 443340723 },
      { offset: 2, length: 2, crc32: 2483454842 },
      { offset: 4, length: 1, crc32: 2226203566 },
    ]);
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    const button = screen.getByRole("button", { name: "Check" });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.create).toHaveBeenCalledTimes(1);

    // The same file again (and another tool): its upload is reused.
    pick(FILE);
    fireEvent.change(screen.getByLabelText("Comes from"), { target: { value: "v2" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(calls.preview).toHaveBeenLastCalledWith("j1", "v2"));
    expect(calls.create).toHaveBeenCalledTimes(1);
    expect(calls.chunks).toEqual([0, 2, 4]);
    expect(calls.cancel).not.toHaveBeenCalled();
  });

  it("cancels a checked job that another file replaces (issue 904)", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });

    const other = job({ id: "j2", upload_name: "other.zip", upload_size: 2 });
    calls.create.mockImplementation(async () => other);
    vi.spyOn(api, "uploadImportChunk").mockImplementation(async (_id, offset, chunk) => ({
      ...other,
      upload_received: offset + chunk.size,
    }));
    pick(new File(["PK"], "other.zip", { type: "application/zip" }));
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("j1"));
    expect(calls.create).toHaveBeenCalledTimes(2);
  });

  it("never cancels an open import another window or client started (issue 1049)", async () => {
    setLanguages(["en-US"]);
    const foreign = job({ id: "f1", upload_name: "theirs.zip", upload_size: 9, upload_received: 9, staged: true, staged_all: true, preview_counts: COUNTS });
    const calls = hub([foreign]);
    mount();

    expect(await screen.findByText("Another import is open here", {}, { timeout: 3000 })).toBeTruthy();
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.create).toHaveBeenCalledTimes(1);
    expect(calls.cancel).not.toHaveBeenCalled();
  });

  it("a duplicated tab never cancels the import of the tab it was copied from (issue 1091)", async () => {
    setLanguages(["en-US"]);
    const theirs = job({ id: "t1", upload_name: "theirs.zip", upload_size: 9, upload_received: 9, staged: true, staged_all: true, preview_counts: COUNTS });
    const calls = hub([theirs]);
    // Duplicating a tab copies its session storage, with the jobs the first
    // tab created and the mark of the page open there.
    window.sessionStorage.setItem("palaia.import.ownJobs", JSON.stringify(["t1"]));
    window.sessionStorage.setItem("palaia.import.pageOpen", "the-first-tab");
    mount();

    expect(await screen.findByText("Another import is open here", {}, { timeout: 3000 })).toBeTruthy();
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.create).toHaveBeenCalledTimes(1);
    expect(calls.cancel).not.toHaveBeenCalled();
  });

  it.each([
    [
      "the format choice",
      { error: "matches several sources", candidates: [{ name: "v2", label: "palaia v2" }, { name: "basic-memory", label: "basic-memory" }] },
      "Which tool does this come from?",
    ],
    ["a failed check", { error: "The zip file is damaged." }, "The zip file is damaged."],
  ])("offers to cancel its own open import at %s (issue 1091)", async (_where, problem, shown) => {
    setLanguages(["en-US"]);
    const calls = hub([job({ staged: true, upload_received: FILE.size, ...problem })]);
    window.sessionStorage.setItem("palaia.import.ownJobs", JSON.stringify(["j1"]));
    mount();

    expect(await screen.findByText(shown)).toBeTruthy();
    const [cancel] = screen.getAllByRole("button", { name: "Cancel this import" });
    expect(screen.getAllByRole("button", { name: "Cancel this import" })).toHaveLength(1);
    fireEvent.click(cancel!);
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("j1"));
  });

  it("shows one cancel button for another client's import at the format choice", async () => {
    setLanguages(["en-US"]);
    hub([
      job({
        staged: true,
        upload_received: FILE.size,
        error: "matches several sources",
        candidates: [{ name: "v2", label: "palaia v2" }, { name: "basic-memory", label: "basic-memory" }],
      }),
    ]);
    mount();

    expect(await screen.findByText("Which tool does this come from?")).toBeTruthy();
    expect(screen.getByText("Another import is open here")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Cancel this import" })).toHaveLength(1);
  });

  it("keeps its own job when the replacement cannot be created (issue 1049)", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByText("What an import would do", {}, { timeout: 3000 });

    calls.create.mockRejectedValue(new ApiError("/api/vaults/notes/import/jobs", 507, { detail: "disk full" }));
    pick(new File(["PK"], "other.zip", { type: "application/zip" }));
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/disk full/)).toBeTruthy();
    expect(calls.cancel).not.toHaveBeenCalled();
  });

  it("cancels another client's open import only on the user's word (issue 1049)", async () => {
    setLanguages(["en-US"]);
    const foreign = job({ id: "f1", upload_name: "theirs.zip", upload_size: 9, upload_received: 9, staged: true, staged_all: true, preview_counts: COUNTS });
    const calls = hub([foreign]);
    mount();

    fireEvent.click(await screen.findByRole("button", { name: "Cancel this import" }, { timeout: 3000 }));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("f1"));
    await waitFor(() => expect(screen.queryByText("Another import is open here")).toBeNull());
  });

  it("keeps following an import after one failed status request (issue 924)", async () => {
    setLanguages(["en-US"]);
    hub([job({ state: "running", staged: true, done: 400, total: 1000, upload_received: FILE.size })]);
    let calls = 0;
    vi.spyOn(api, "importJob").mockImplementation(async () => {
      calls += 1;
      if (calls === 1) throw new ApiError("/api/import/jobs/j1", 502, { detail: "bad gateway" });
      return job({ state: "running", done: 700, total: 1000, upload_received: FILE.size });
    });
    mount();

    expect(await screen.findByText("No answer from palaia just now", {}, { timeout: 3000 })).toBeTruthy();
    expect(await screen.findByText(/700 of 1000/, {}, { timeout: 3000 })).toBeTruthy();
    expect(screen.queryByText("No answer from palaia just now")).toBeNull();
  });

  it("goes on from the hub's offset when a chunk is refused as out of place", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    let refused = false;
    vi.spyOn(api, "uploadImportChunk").mockImplementation(async (_id, offset, chunk) => {
      if (!refused) {
        refused = true;
        throw new ApiError("/upload", 409, { job: job({ upload_received: 4 }) });
      }
      calls.chunks.push(offset);
      return job({ upload_received: offset + chunk.size });
    });
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    await screen.findByText("What an import would do", {}, { timeout: 3000 });
    expect(calls.chunks).toEqual([4]);
  });

  it("asks which tool when the files match several, and checks again with the pick", async () => {
    setLanguages(["en-US"]);
    const calls = hub([
      job({
        staged: true,
        upload_received: FILE.size,
        error: "matches several sources",
        candidates: [
          { name: "v2", label: "palaia v2" },
          { name: "basic-memory", label: "basic-memory" },
        ],
      }),
    ]);
    mount();

    expect(await screen.findByText("Which tool does this come from?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "basic-memory" }));
    await waitFor(() => expect(calls.preview).toHaveBeenCalledWith("j1", "basic-memory"));
  });

  it("refuses a file over the largest import before uploading anything", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    vi.spyOn(api, "importSources").mockResolvedValue({ ...SOURCES, max_upload_bytes: 3 });
    mount();

    await screen.findByRole("option", { name: "notes" });
    pick(FILE);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText(/over the limit of/)).toBeTruthy();
    expect(calls.create).not.toHaveBeenCalled();
  });

  it("speaks German in a German browser, also for a stopped import", async () => {
    setLanguages(["de-DE"]);
    hub([job({ state: "failed", staged: true, upload_received: FILE.size, error: "disk full." })]);
    mount();

    expect(await screen.findByText("Der Import ist stehen geblieben")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Fortsetzen" })).toBeTruthy();
    expect(screen.getByLabelText("Exportdatei")).toBeTruthy();
  });

  describe("connect directly (issue 1301)", () => {
    const ADDRESS = "https://notes.example.com/mcp";
    const SERVER = {
      key: "import-basic-memory",
      kind: "http",
      target: ADDRESS,
      display_name: "basic-memory (notes.example.com)",
      profiles: [],
      up: true,
      status: "running",
      sign_in: null,
      sign_in_refused: false,
    } as unknown as GatewayUpstream;

    function live(servers: LiveServer[] = [], connected: GatewayUpstream[] = []) {
      hub();
      vi.spyOn(api, "importSources").mockResolvedValue({
        ...SOURCES,
        sources: [
          { name: "v2", label: "palaia v2", live: false },
          { name: "basic-memory", label: "basic-memory", live: true, example_url: ADDRESS },
        ],
      });
      vi.spyOn(api, "liveServers").mockResolvedValue(servers);
      vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue(connected);
      let current = job({ transport: "live", server: SERVER.key, origin: "My notes" });
      const create = vi.spyOn(api, "createLiveImportJob").mockImplementation(async () => current);
      const preview = vi.spyOn(api, "previewImportJob").mockImplementation(async () => {
        current = { ...current, state: "previewing", error: null, done: 4, total: 9 };
        return current;
      });
      const poll = vi.spyOn(api, "importJob").mockImplementation(async () => current);
      return { create, preview, poll, set: (next: Partial<ImportJob>) => (current = { ...current, ...next }) };
    }

    async function choose() {
      mount();
      await screen.findByRole("option", { name: "basic-memory" });
      fireEvent.change(screen.getByLabelText("Comes from"), {
        target: { value: "basic-memory" },
      });
    }

    /** From now on the server with this key can be read; none when null. */
    function offers(key: string | null) {
      vi.spyOn(api, "liveServers").mockResolvedValue(
        key ? [{ key, name: SERVER.display_name, sign_in_needed: false }] : [],
      );
    }

    /** Enter the address of a new server and check it. */
    function enter(accessKey = "") {
      fireEvent.change(screen.getByLabelText(/Address of basic-memory/), {
        target: { value: ADDRESS },
      });
      fireEvent.change(screen.getByLabelText(/^Access key/), { target: { value: accessKey } });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    }

    /** A name of its own for the key: storing it replaces no other secret. */
    const SECRET = expect.stringMatching(/^import-basic-memory\.[0-9a-f]{12}$/) as unknown as string;

    /** What a new connection leaves: both are gone again. */
    function removals() {
      return {
        connection: vi.spyOn(api, "disconnectGatewayUpstream").mockResolvedValue(undefined),
        secret: vi.spyOn(api, "deleteUnusedSecret").mockResolvedValue(undefined),
      };
    }

    const NEEDS_SIGN_IN = {
      ...SERVER,
      up: false,
      sign_in: { state: "sign_in_needed" } as unknown as GatewayUpstream["sign_in"],
    };
    const SIGN_IN_OPTIONS = {
      key: SERVER.key,
      issuer: "https://login.example.com",
      resource: ADDRESS,
      offered_scopes: [],
      default_scopes: [],
      registration: "dynamic",
      redirect_uri: "https://hub.example.com/cb",
      return_via: "dashboard",
    } as unknown as UpstreamSignInOptions;

    it("reads a connected server without a file, and shows how far it is", async () => {
      setLanguages(["en-US"]);
      const calls = live([{ key: "bm", name: "My notes", sign_in_needed: false }], [
        { ...SERVER, key: "bm" },
      ]);
      await choose();
      expect(screen.queryByLabelText(/export file/i, { selector: "input" })).toBeNull();
      await screen.findByRole("option", { name: "My notes" });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      expect(await screen.findByText(/4 of 9 items read/)).toBeTruthy();
      expect(calls.create).toHaveBeenCalledWith("notes", { source: "basic-memory", server: "bm" });
      calls.set({ state: "open", staged: true, preview_counts: COUNTS });
      expect(
        await screen.findByText("What an import would do", {}, { timeout: 3000 }),
      ).toBeTruthy();
    });

    it("still takes an export file", async () => {
      setLanguages(["en-US"]);
      live();
      await choose();
      fireEvent.change(screen.getByLabelText("How"), { target: { value: "file" } });
      expect(screen.getByLabelText(/export file/i, { selector: "input" })).toBeTruthy();
    });

    it("connects an address with an access key, giving no AI app its tools", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      const store = vi.spyOn(api, "storeSecret").mockResolvedValue({} as never);
      const connect = vi.spyOn(api, "connectGatewayUpstream").mockResolvedValue(SERVER);
      await choose();
      offers(SERVER.key);
      const check = screen.getByRole("button", { name: "Connect" });
      expect(check).toBeDisabled();
      fireEvent.change(screen.getByLabelText(/Address of basic-memory/), {
        target: { value: ADDRESS },
      });
      // Pasted with a space at its end, as copying often leaves one.
      fireEvent.change(screen.getByLabelText(/^Access key/), { target: { value: "k3y " } });
      fireEvent.click(check);
      await waitFor(() => expect(calls.create).toHaveBeenCalled());
      expect(store).toHaveBeenCalledExactlyOnceWith(SECRET, "k3y");
      expect(connect).toHaveBeenCalledExactlyOnceWith({
        key: SERVER.key,
        kind: "http",
        display_name: SERVER.display_name,
        url: ADDRESS,
        auth: { secret_name: store.mock.calls[0]?.[0] },
      });
    });

    it("opens the sign-in when the server asks for one, and reads nothing before it", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      const connect = vi
        .spyOn(api, "connectGatewayUpstream")
        .mockResolvedValueOnce({ ...SERVER, up: false, sign_in_refused: true })
        .mockResolvedValueOnce({
          ...SERVER,
          up: false,
          sign_in: { state: "needed" } as unknown as GatewayUpstream["sign_in"],
        });
      const remove = removals();
      const options = vi
        .spyOn(api, "getUpstreamSignInOptions")
        .mockResolvedValue(SIGN_IN_OPTIONS);
      vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
        authorization_url: "https://login.example.com/authorize",
        redirect_uri: "https://hub.example.com/cb",
        return_via: "dashboard",
      } as never);
      vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: true } as never);
      // The browser blocks the tab here: the dialog has the link instead.
      const open = vi.spyOn(window, "open").mockReturnValue(null);
      await choose();
      enter();
      // With the click itself: later no browser allows a new tab.
      expect(open).toHaveBeenCalledTimes(1);
      expect(await screen.findByRole("dialog")).toBeTruthy();
      expect(await screen.findByRole("link", { name: "Open the sign-in page" })).toBeTruthy();
      expect(screen.getByText(/login\.example\.com/)).toBeTruthy();
      expect(remove.connection).toHaveBeenCalledExactlyOnceWith(SERVER.key);
      // Only the import reads it: no AI app acts there as the owner.
      expect(screen.queryByText(/acts as you/)).toBeNull();
      expect(connect.mock.calls[1]?.[0]).toMatchObject({ oauth: {} });
      expect(options).toHaveBeenCalledTimes(1);
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("does not stay connected to another kind of server, and says so", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      const store = vi.spyOn(api, "storeSecret").mockResolvedValue({} as never);
      vi.spyOn(api, "connectGatewayUpstream").mockResolvedValue(SERVER);
      const remove = removals();
      await choose();
      enter("k3y");
      expect(
        await screen.findByText(/does not offer what palaia needs to read basic-memory/),
      ).toBeTruthy();
      expect(remove.connection).toHaveBeenCalledExactlyOnceWith(SERVER.key);
      expect(remove.secret).toHaveBeenCalledExactlyOnceWith(store.mock.calls[0]?.[0]);
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("keeps a connection made here that worked, whatever fails later", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      vi.spyOn(api, "storeSecret").mockResolvedValue({} as never);
      vi.spyOn(api, "connectGatewayUpstream").mockResolvedValue(SERVER);
      const remove = removals();
      calls.create.mockRejectedValue(new ApiError("/x", 502, { detail: "Not now." }));
      await choose();
      offers(SERVER.key);
      enter("k3y");
      await waitFor(() => expect(calls.create).toHaveBeenCalledTimes(1));

      // The same address again, and now palaia cannot tell what it offers.
      vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue([SERVER]);
      vi.spyOn(api, "liveServers").mockRejectedValue(
        new ApiError("/x", 502, { detail: "The hub is busy." }),
      );
      await waitFor(() => expect(screen.getByRole("button", { name: "Connect" })).toBeEnabled());
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      expect(await screen.findByText(/The hub is busy/)).toBeTruthy();
      expect(remove.connection).not.toHaveBeenCalled();
      expect(remove.secret).not.toHaveBeenCalled();
    });

    it("leaves a server alone that was connected before", async () => {
      setLanguages(["en-US"]);
      const calls = live([], [{ ...SERVER, key: "mine" }]);
      const remove = removals();
      await choose();
      enter();
      expect(await screen.findByText(/does not offer what palaia needs/)).toBeTruthy();
      expect(remove.connection).not.toHaveBeenCalled();
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("lets the owner sign in after entering a client of their own", async () => {
      setLanguages(["en-US"]);
      live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: true }], [NEEDS_SIGN_IN]);
      vi.spyOn(api, "getUpstreamSignInOptions")
        .mockResolvedValueOnce({ ...SIGN_IN_OPTIONS, registration: "needs-client" })
        .mockResolvedValue({ ...SIGN_IN_OPTIONS, registration: "pre-registered" });
      vi.spyOn(api, "setUpstreamSignInClient").mockResolvedValue({} as never);
      const start = vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
        authorization_url: "https://login.example.com/authorize",
        redirect_uri: "https://hub.example.com/cb",
        return_via: "dashboard",
        expires_at: 1,
      });
      vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: true } as never);
      await choose();
      fireEvent.change(await screen.findByLabelText("Server"), { target: { value: SERVER.key } });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      const dialog = await screen.findByRole("dialog");
      fireEvent.change(await within(dialog).findByLabelText("Client ID"), {
        target: { value: "mine" },
      });
      fireEvent.click(within(dialog).getByRole("button", { name: "Save client" }));
      fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
      await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    });

    it("does not stay connected to a server that wants a sign-in but offers none", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      vi.spyOn(api, "connectGatewayUpstream")
        .mockResolvedValueOnce({ ...SERVER, up: false, sign_in_refused: true })
        .mockResolvedValueOnce(NEEDS_SIGN_IN);
      const remove = removals();
      vi.spyOn(api, "getUpstreamSignInOptions").mockRejectedValue(
        new ApiError("/x", 400, { detail: "This server names no sign-in." }),
      );
      await choose();
      enter();
      expect(await screen.findByText(/palaia could not open one.*names no sign-in/)).toBeTruthy();
      expect(remove.connection).toHaveBeenCalledTimes(2); // without, then with a sign-in
      expect(remove.secret).not.toHaveBeenCalled(); // no key was entered, so none is its own
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(screen.queryByRole("option", { name: /sign-in needed/ })).toBeNull();
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("leaves an earlier connection alone whose sign-in cannot be opened", async () => {
      setLanguages(["en-US"]);
      live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: true }], [NEEDS_SIGN_IN]);
      const remove = removals();
      vi.spyOn(api, "getUpstreamSignInOptions").mockRejectedValue(
        new ApiError("/x", 502, { detail: "The sign-in service is away." }),
      );
      await choose();
      fireEvent.change(await screen.findByLabelText("Server"), { target: { value: SERVER.key } });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      expect(await screen.findByText(/The sign-in service is away/)).toBeTruthy();
      expect(remove.connection).not.toHaveBeenCalled();
      expect(remove.secret).not.toHaveBeenCalled();
      expect(screen.getByRole("option", { name: /sign-in needed/ })).toBeTruthy();
    });

    it.each([
      ["reads an earlier connection of the right kind", false, true],
      ["keeps an earlier connection of another kind", false, false],
      ["removes one made here when it is another kind", true, false],
    ])("after the sign-in %s", async (_what, madeHere, right) => {
      setLanguages(["en-US"]);
      const calls = madeHere
        ? live()
        : live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: true }], [NEEDS_SIGN_IN]);
      vi.spyOn(api, "connectGatewayUpstream")
        .mockResolvedValueOnce({ ...SERVER, up: false, sign_in_refused: true })
        .mockResolvedValueOnce(NEEDS_SIGN_IN);
      const remove = removals();
      vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(SIGN_IN_OPTIONS);
      vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
        authorization_url: "https://login.example.com/authorize",
        redirect_uri: "https://hub.example.com/cb",
        return_via: "dashboard",
      } as never);
      vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: false } as never);
      const probe = vi.spyOn(api, "probeGatewayUpstream").mockResolvedValue(SERVER);
      await choose();
      if (madeHere) enter();
      else {
        fireEvent.change(await screen.findByLabelText("Server"), { target: { value: SERVER.key } });
        fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      }
      await screen.findByRole("dialog");
      remove.connection.mockClear();
      offers(right ? SERVER.key : null);
      // No second click: the dialog goes to the service's page by itself.
      await waitFor(() => expect(api.startUpstreamSignIn).toHaveBeenCalled());
      await waitFor(() => {
        fireEvent(window, new Event("focus"));
        expect(probe).toHaveBeenCalled();
      });
      if (right) {
        await waitFor(() => expect(calls.create).toHaveBeenCalled());
        expect(remove.connection).not.toHaveBeenCalled();
      } else {
        expect(await screen.findByText(/does not offer what palaia needs/)).toBeTruthy();
        expect(remove.connection.mock.calls).toEqual(madeHere ? [[SERVER.key]] : []);
        expect(calls.create).not.toHaveBeenCalled();
      }
    });

    it("cancels an import while palaia still reads the service", async () => {
      setLanguages(["en-US"]);
      const calls = live([{ key: "bm", name: "My notes", sign_in_needed: false }], [
        { ...SERVER, key: "bm" },
      ]);
      const cancel = vi.spyOn(api, "cancelImportJob").mockResolvedValue({} as never);
      await choose();
      await screen.findByRole("option", { name: "My notes" });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      await screen.findByText(/4 of 9 items read/);
      fireEvent.click(screen.getByRole("button", { name: "Cancel this import" }));
      await waitFor(() => expect(cancel).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(screen.queryByText(/items read/)).toBeNull());

      // Once everything is read there is nothing to stop.
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      await screen.findByText(/4 of 9 items read/);
      calls.set({ staged: true });
      await waitFor(
        () => expect(screen.queryByRole("button", { name: "Cancel this import" })).toBeNull(),
        { timeout: 3000 },
      );
    });

    it("removes a server it cannot reach again and says why", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      vi.spyOn(api, "connectGatewayUpstream").mockResolvedValue({
        ...SERVER,
        up: false,
        status: "connection refused",
      });
      const remove = removals().connection;
      await choose();
      fireEvent.change(screen.getByLabelText(/Address of basic-memory/), {
        target: { value: ADDRESS },
      });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      expect(await screen.findByText(/connection refused/)).toBeTruthy();
      expect(remove).toHaveBeenCalledWith(SERVER.key);
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("offers to read again when reading stopped half way", async () => {
      setLanguages(["en-US"]);
      const calls = live([{ key: "bm", name: "My notes", sign_in_needed: false }], [
        { ...SERVER, key: "bm" },
      ]);
      await choose();
      await screen.findByRole("option", { name: "My notes" });
      fireEvent.click(screen.getByRole("button", { name: "Connect" }));
      await screen.findByText(/4 of 9 items read/);
      calls.set({ state: "open", error: "The connection to My notes failed" });
      expect(
        await screen.findByText("The connection to My notes failed", {}, { timeout: 3000 }),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: /^Import \d/ })).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Read again" }));
      await waitFor(() => expect(calls.preview).toHaveBeenCalledTimes(2));
    });

    describe("a service read with an access key", () => {
      const ZEP = "https://api.example.com/v4";

      async function chooseService(extra: Partial<ImportSources["sources"][number]>) {
        setLanguages(["en-US"]);
        const calls = live();
        const servers = vi.spyOn(api, "liveServers");
        const store = vi.spyOn(api, "storeSecret");
        vi.spyOn(api, "importSources").mockResolvedValue({
          ...SOURCES,
          sources: [
            { name: "zep", label: "Zep", live: true, live_kind: "api", example_url: ZEP, ...extra },
          ],
        });
        mount();
        await screen.findByRole("option", { name: "Zep" });
        fireEvent.change(screen.getByLabelText("Comes from"), { target: { value: "zep" } });
        return { ...calls, servers, store };
      }

      it("fills in the hosted address and hands the key over with the import only", async () => {
        const calls = await chooseService({ address: ZEP, key_required: true });
        expect(screen.getByLabelText<HTMLInputElement>(/Address of Zep/).value).toBe(ZEP);
        const check = screen.getByRole("button", { name: "Connect" });
        expect(check).toBeDisabled();
        const key = screen.getByLabelText<HTMLInputElement>(/^Access key/);
        expect(key.type).toBe("password");
        fireEvent.change(key, { target: { value: "k3y" } });
        fireEvent.click(check);
        expect(await screen.findByText(/4 of 9 items read/)).toBeTruthy();
        expect(calls.create).toHaveBeenCalledExactlyOnceWith("notes", {
          source: "zep",
          address: ZEP,
          access_key: "k3y",
        });
        expect(calls.servers).not.toHaveBeenCalled();
        expect(calls.store).not.toHaveBeenCalled();
      });

      it("asks for the address of a service without a hosted one, the key being optional", async () => {
        const calls = await chooseService({ address: "", key_required: false });
        const check = screen.getByRole("button", { name: "Connect" });
        expect(check).toBeDisabled();
        fireEvent.change(screen.getByLabelText(/Address of Zep/), { target: { value: ZEP } });
        fireEvent.click(check);
        await waitFor(() =>
          expect(calls.create).toHaveBeenCalledWith("notes", {
            source: "zep",
            address: ZEP,
            access_key: "",
          }),
        );
      });
    });
  });
});
