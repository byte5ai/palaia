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
    updated_at: "2026-12-11T10:00:00Z",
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
    reason_kinds: {
      "non-markdown attachment": "not_a_note",
      "maps to the same permalink as 'hot/a.md'": "duplicate",
    },
    ...overrides,
  };
}

function setLanguages(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

function mount(path = "/memories/import") {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[path]}>
        <ImportMemories />
      </MemoryRouter>
    </ToastProvider>,
    { wrapper: BrowserLocaleProvider },
  );
}

function pick(file: File) {
  fireEvent.change(screen.getByLabelText(/choose file|datei wählen/i), {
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
  vi.spyOn(api, "importJobs").mockImplementation(async (key) => jobs.filter((j) => j.vault === key));
  vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue([]);
  vi.spyOn(api, "liveServers").mockResolvedValue([]);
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
  vi.spyOn(api, "importJob").mockImplementation(async (id) => {
    const known = jobs.find((j) => j.id === id);
    if (known && current.id !== id) current = known;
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

const PREVIEW = { timeout: 3000 };
/** An open import with its preview ready. */
const READY = { staged: true, staged_all: true, upload_received: FILE.size, preview_counts: COUNTS };

describe("Memories › Import (issue 739, 782)", () => {
  it("goes from a dropped file to its own preview page, and on to the end", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    mount();

    await screen.findByText("Which tool are your notes in?");
    pick(FILE);

    expect(await screen.findByText("2 new notes", {}, PREVIEW)).toBeTruthy();
    expect(calls.create).toHaveBeenCalledExactlyOnceWith("notes", {
      source: "auto",
      filename: "export.zip",
      size: FILE.size,
      last_modified: FILE.lastModified,
    });
    expect(calls.chunks).toEqual([0, 2, 4]);
    // The choice is gone: a page of its own, with one next step.
    expect(screen.queryByText("Which tool are your notes in?")).toBeNull();
    expect(screen.getByText("from palaia v2 into your memory “notes”")).toBeTruthy();
    expect(screen.getByText("1 more is already there.")).toBeTruthy();
    // What stays behind is said in plain words, not the hub's.
    expect(screen.getByText("1 note is missing")).toBeTruthy();
    expect(screen.getByText(/The same note is in there twice/)).toBeTruthy();
    expect(screen.queryByText(/permalink/)).toBeNull();

    expect(screen.getByRole("radio", { name: "Automatically" })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("button", { name: "Import 2 notes" }));
    expect(await screen.findByText("palaia is importing your notes")).toBeTruthy();
    expect(calls.start).toHaveBeenCalledWith("j1", "auto");
    expect(await screen.findByText("2 notes are here", {}, PREVIEW)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Show notes" })).toHaveAttribute(
      "href",
      "/memories?memory=notes",
    );
  }, 15_000);

  it.each([
    ["unset", true, "Suggest", "suggest"],
    ["unset", false, "No", "off"],
    ["off", true, "No", "off"],
  ] as const)(
    "starts the tidy-up answer of a memory set to %s (model there: %s) at %s (SPEC-702)",
    async (mode, model, name, answer) => {
      setLanguages(["en-US"]);
      const calls = hub([job(READY)], mode);
      vi.spyOn(api, "getConsolidation").mockResolvedValue({ ...tidying(mode), model_active: model });
      mount();

      const start = await screen.findByRole("button", { name: "Import 2 notes" }, PREVIEW);
      expect(screen.getByRole("radio", { name })).toHaveAttribute("aria-checked", "true");
      // Only a first answer becomes the memory's setting, and says so.
      expect(screen.queryByText(/Applies to “notes” from now on/) !== null).toBe(mode === "unset");
      fireEvent.click(start);
      await waitFor(() => expect(calls.start).toHaveBeenCalledWith("j1", answer));
    },
  );

  it("asks nothing on a hub that does not know consolidation", async () => {
    setLanguages(["en-US"]);
    const calls = hub([job(READY)]);
    vi.spyOn(api, "getConsolidation").mockRejectedValue(new ApiError("/x", 404, { detail: "Not Found" }));
    mount();

    fireEvent.click(await screen.findByRole("button", { name: "Import 2 notes" }, PREVIEW));
    expect(screen.queryByRole("radiogroup")).toBeNull();
    await waitFor(() => expect(calls.start).toHaveBeenCalledWith("j1", undefined));
  });

  it("previews into another memory without reading again", async () => {
    setLanguages(["en-US"]);
    const calls = hub([job(READY)]);
    mount();

    fireEvent.change(await screen.findByLabelText("Memory", {}, PREVIEW), { target: { value: "work" } });
    await waitFor(() => expect(calls.preview).toHaveBeenCalledWith("j1", { memory: "work" }));
    expect(calls.create).not.toHaveBeenCalled();
  });

  it("shows new notes by folder, without the one folder they all sit in", async () => {
    setLanguages(["en-US"]);
    hub([job(READY)]);
    const note = (path: string) => ({
      source_path: path, permalink: path, destination: "note", outcome: "created", detail: "", commit: null,
    }) as ImportReport["items"][number];
    vi.spyOn(api, "importJobReport").mockResolvedValue(
      report({
        created: 3,
        items: [note("vault/projects/a.md"), note("vault/projects/x/b.md"), note("vault/c.md")],
      }),
    );
    mount();

    const list = await screen.findByRole("list", { name: "New notes by folder" }, PREVIEW);
    expect(within(list).getAllByRole("listitem").map((row) => row.textContent)).toEqual([
      "projects2",
      "Without a folder1",
    ]);
  });

  it("opens where an import stands, in whichever memory", async () => {
    setLanguages(["en-US"]);
    const running = job({ vault: "work", state: "running", staged: true, done: 400, total: 1000 });
    hub([running]);
    vi.spyOn(api, "importJob").mockResolvedValue({ ...running, done: 600 });
    mount();

    expect(await screen.findByText("palaia is importing your notes")).toBeTruthy();
    expect(screen.getByText("400 of 1,000")).toBeTruthy();
    expect(await screen.findByText("600 of 1,000", {}, PREVIEW)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("starts at the choice when nothing is open, also after a finished import", async () => {
    setLanguages(["en-US"]);
    hub([job({ ...READY, state: "done", counts: COUNTS })]);
    mount();

    expect(await screen.findByText("Which tool are your notes in?")).toBeTruthy();
  });

  it("lists what was begun, and gives it up only on the person's word (issue 1049)", async () => {
    setLanguages(["en-US"]);
    const calls = hub([job({ id: "f1", detected_source: "v2", ...READY, upload_name: "older.zip" })]);
    mount("/memories/import?new=1");

    expect(await screen.findByText("Import from palaia v2")).toBeTruthy();
    pick(FILE);
    await screen.findByText("2 new notes", {}, PREVIEW);
    expect(calls.cancel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("link", { name: "All tools" }));
    fireEvent.click((await screen.findAllByRole("button", { name: "Discard" })).at(-1)!);
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledExactlyOnceWith("f1"));
  });

  it("does not open an import an AI app still sends files for", async () => {
    setLanguages(["en-US"]);
    hub([job({ transport: "session", upload_size: 0 })]);
    mount();

    expect(await screen.findByText("Which tool are your notes in?")).toBeTruthy();
    expect(screen.getByText("Begun, not finished")).toBeTruthy();
  });

  it("continues a cut-off upload from where the hub says it stands", async () => {
    setLanguages(["en-US"]);
    const calls = hub([job({ upload_received: 2 })]);
    held([{ offset: 0, length: 2, crc32: 443340723 }]);
    mount();

    expect(await screen.findByText("The file did not arrive completely")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Choose file again" }));
    await screen.findByText("Which tool are your notes in?");
    pick(FILE);

    await screen.findByText("2 new notes", {}, PREVIEW);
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
      const calls = hub([job({ id: "cut", upload_received: 2, upload_last_modified: modified })]);
      held([{ offset: 0, length: 2, crc32: crc }]);
      mount("/memories/import?new=1");

      await screen.findByText("Which tool are your notes in?");
      pick(FILE);
      await screen.findByText("2 new notes", {}, PREVIEW);
      expect(calls.create).toHaveBeenCalledTimes(1);
      expect(calls.chunks).toEqual([0, 2, 4]);
    },
  );

  it("creates one job for a file chosen twice in a row (issue 923)", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    mount();

    await screen.findByText("Which tool are your notes in?");
    const input = screen.getByLabelText(/choose file/i);
    fireEvent.change(input, { target: { files: [FILE] } });
    fireEvent.change(input, { target: { files: [FILE] } });
    await screen.findByText("2 new notes", {}, PREVIEW);
    expect(calls.create).toHaveBeenCalledTimes(1);
  });

  it("stops an upload the person gives up", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    let arrive = () => {};
    vi.spyOn(api, "uploadImportChunk").mockImplementation(
      (_id, offset, chunk) =>
        new Promise((resolve) => {
          arrive = () => resolve(job({ upload_received: offset + chunk.size }));
        }),
    );
    mount();

    await screen.findByText("Which tool are your notes in?");
    pick(FILE);
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    arrive();
    expect(await screen.findByText("Which tool are your notes in?")).toBeTruthy();
    expect(calls.cancel).toHaveBeenCalledWith("j1");
    expect(calls.preview).not.toHaveBeenCalled();
  });

  it("keeps following an import after one failed status request (issue 924)", async () => {
    setLanguages(["en-US"]);
    const running = job({ state: "running", staged: true, done: 400, total: 1000 });
    hub([running]);
    let calls = 0;
    vi.spyOn(api, "importJob").mockImplementation(async () => {
      calls += 1;
      if (calls === 1) throw new ApiError("/api/import/jobs/j1", 502, { detail: "bad gateway" });
      return { ...running, done: 700 };
    });
    mount();

    expect(await screen.findByText("No answer from palaia just now", {}, PREVIEW)).toBeTruthy();
    expect(await screen.findByText("700 of 1,000", {}, PREVIEW)).toBeTruthy();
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

    await screen.findByText("Which tool are your notes in?");
    pick(FILE);
    await screen.findByText("2 new notes", {}, PREVIEW);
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
    await waitFor(() => expect(calls.preview).toHaveBeenCalledWith("j1", { source: "basic-memory" }));
  });

  it("takes the tool's name for a file nothing recognised", async () => {
    setLanguages(["en-US"]);
    const calls = hub([
      job({ staged: true, staged_all: true, upload_received: FILE.size, error: "Unknown." }),
    ]);
    mount();

    fireEvent.change(await screen.findByRole("combobox", { name: "Which tool are your notes in?" }), {
      target: { value: "basic-memory" },
    });
    await waitFor(() => expect(calls.preview).toHaveBeenCalledWith("j1", { source: "basic-memory" }));
  });

  it.each([
    ["a file nothing recognised", { error: "The zip file is damaged." }, "The zip file is damaged."],
    ["a check a restart cut off", { error: null }, "palaia was interrupted. Nothing was imported."],
  ])("offers a way on and a way out after %s", async (_what, state, shown) => {
    setLanguages(["en-US"]);
    const calls = hub([job({ staged: true, staged_all: true, upload_received: FILE.size, ...state })]);
    mount();

    expect(await screen.findByText(shown)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls.preview).toHaveBeenCalledWith("j1", {}));
  });

  it("refuses a file over the largest import before uploading anything", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    vi.spyOn(api, "importSources").mockResolvedValue({ ...SOURCES, max_upload_bytes: 3 });
    mount();

    await screen.findByText("Which tool are your notes in?");
    pick(FILE);
    expect(await screen.findByText(/more than the .* palaia takes at once/)).toBeTruthy();
    expect(calls.create).not.toHaveBeenCalled();
  });

  it("speaks German, and a stopped import can go on or be given up", async () => {
    setLanguages(["de-DE"]);
    const calls = hub([job({ state: "failed", staged: true, upload_received: FILE.size, error: "Kein Platz." })]);
    mount();

    expect(await screen.findByText("Der Import ist stehen geblieben")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Weitermachen" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Verwerfen" }));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("j1"));
    expect(await screen.findByText("In welchem Tool sind deine Notizen?")).toBeTruthy();
  });

  it("shows an import another window started meanwhile instead of an error", async () => {
    setLanguages(["en-US"]);
    const ready = job(READY);
    const calls = hub([ready]);
    mount();

    const start = await screen.findByRole("button", { name: "Import 2 notes" }, PREVIEW);
    calls.start.mockRejectedValue(new ApiError("/x", 409, { detail: "It is done." }));
    vi.spyOn(api, "importJob").mockResolvedValue({ ...ready, state: "done", counts: COUNTS });
    fireEvent.click(start);
    expect(await screen.findByText("2 notes are here", {}, PREVIEW)).toBeTruthy();
  });

  it("takes a chat app's answer as text", async () => {
    setLanguages(["en-US"]);
    const calls = hub();
    vi.spyOn(api, "importSources").mockResolvedValue({
      ...SOURCES,
      chunk_bytes: 1000,
      sources: [{ name: "chatgpt", label: "ChatGPT memory" }],
    });
    calls.create.mockImplementation(async (_key, body) => job({ upload_size: body.size }));
    mount();

    fireEvent.click(await screen.findByRole("link", { name: "ChatGPT" }));
    const answer = "palaia-export: chatgpt\n## Other\n[unknown] - Likes tea";
    expect(screen.getByRole("button", { name: "Preview" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Answer from ChatGPT"), { target: { value: answer } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() =>
      expect(calls.create).toHaveBeenCalledWith(
        "notes",
        expect.objectContaining({ source: "chatgpt", filename: "chatgpt-memory.txt", size: answer.length }),
      ),
    );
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
      secret_names: [],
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
      mount("/memories/import?tool=basic-memory");
      await screen.findByLabelText(/Address of basic-memory/);
    }

    /** The first page, where a tool palaia is connected to has its card. */
    async function start(button: string) {
      mount();
      return screen.findByRole("button", { name: button });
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
      fireEvent.click(screen.getByRole("button", { name: "Connect and read" }));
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
      fireEvent.click(await start("Read notes"));
      expect(await screen.findByText("4 of 9")).toBeTruthy();
      expect(calls.create).toHaveBeenCalledWith("notes", { source: "basic-memory", server: "bm" });
      calls.set({ state: "open", staged: true, preview_counts: COUNTS });
      expect(
        await screen.findByText("2 new notes", {}, { timeout: 3000 }),
      ).toBeTruthy();
    });

    it("still takes an export file, and says how to make one", async () => {
      setLanguages(["en-US"]);
      live();
      await choose();
      expect(screen.getByText("Use an export file instead")).toBeTruthy();
      expect(screen.getByLabelText(/choose file/i)).toBeTruthy();
    });

    it("disconnects a server that only the import reads", async () => {
      setLanguages(["en-US"]);
      live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: false }], [SERVER]);
      const remove = removals();
      fireEvent.click(await start("Disconnect"));
      await waitFor(() =>
        expect(remove.connection).toHaveBeenCalledExactlyOnceWith(SERVER.key),
      );
      await waitFor(() => expect(screen.queryByText("Connected")).toBeNull());
    });

    it("connects an address with an access key, giving no AI app its tools", async () => {
      setLanguages(["en-US"]);
      const calls = live();
      const store = vi.spyOn(api, "storeSecret").mockResolvedValue({} as never);
      const connect = vi.spyOn(api, "connectGatewayUpstream").mockResolvedValue(SERVER);
      await choose();
      offers(SERVER.key);
      const check = screen.getByRole("button", { name: "Connect and read" });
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
      await waitFor(() => expect(screen.getByRole("button", { name: "Connect and read" })).toBeEnabled());
      fireEvent.click(screen.getByRole("button", { name: "Connect and read" }));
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
      const signIn = vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
        authorization_url: "https://login.example.com/authorize",
        redirect_uri: "https://hub.example.com/cb",
        return_via: "dashboard",
        expires_at: 1,
      });
      vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: true } as never);
      fireEvent.click(await start("Sign in"));
      const dialog = await screen.findByRole("dialog");
      fireEvent.change(await within(dialog).findByLabelText("Client ID"), {
        target: { value: "mine" },
      });
      fireEvent.click(within(dialog).getByRole("button", { name: "Save client" }));
      fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
      await waitFor(() => expect(signIn).toHaveBeenCalledTimes(1));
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
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("goes on with an import that was cut off when its server is read again", async () => {
      setLanguages(["en-US"]);
      const calls = live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: false }], [SERVER]);
      const cut = calls.set({
        source: "basic-memory",
        state: "open",
        staged: false,
        error: "signed out",
        preview_counts: null,
      });
      vi.spyOn(api, "importJobs").mockResolvedValue([cut]);
      mount("/memories/import?new=1");
      fireEvent.click((await screen.findAllByRole("button", { name: "Read notes" }))[0]!);
      await waitFor(() => expect(calls.preview).toHaveBeenCalledOnce());
      expect(calls.preview.mock.calls[0]?.[0]).toBe(cut.id);
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("leaves an earlier connection alone whose sign-in cannot be opened", async () => {
      setLanguages(["en-US"]);
      live([{ key: SERVER.key, name: "basic-memory", sign_in_needed: true }], [NEEDS_SIGN_IN]);
      const remove = removals();
      vi.spyOn(api, "getUpstreamSignInOptions").mockRejectedValue(
        new ApiError("/x", 502, { detail: "The sign-in service is away." }),
      );
      fireEvent.click(await start("Sign in"));
      expect(await screen.findByText(/The sign-in service is away/)).toBeTruthy();
      expect(remove.connection).not.toHaveBeenCalled();
      expect(remove.secret).not.toHaveBeenCalled();
      expect(screen.getByText("Sign-in needed")).toBeTruthy();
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
      if (madeHere) {
        await choose();
        enter();
      } else fireEvent.click(await start("Sign in"));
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
      fireEvent.click(await start("Read notes"));
      await screen.findByText("4 of 9");
      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(cancel).toHaveBeenCalledTimes(1));

      // Once everything is read there is nothing to stop.
      fireEvent.click(await screen.findByRole("button", { name: "Read notes" }));
      await screen.findByText("4 of 9");
      calls.set({ staged: true });
      await waitFor(
        () => expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull(),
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
      fireEvent.click(screen.getByRole("button", { name: "Connect and read" }));
      expect(await screen.findByText(/connection refused/)).toBeTruthy();
      expect(remove).toHaveBeenCalledWith(SERVER.key);
      expect(calls.create).not.toHaveBeenCalled();
    });

    it("offers to read again when reading stopped half way", async () => {
      setLanguages(["en-US"]);
      const calls = live([{ key: "bm", name: "My notes", sign_in_needed: false }], [
        { ...SERVER, key: "bm" },
      ]);
      fireEvent.click(await start("Read notes"));
      await screen.findByText("4 of 9");
      calls.set({ state: "open", error: "The connection to My notes failed" });
      expect(
        await screen.findByText("The connection to My notes failed", {}, { timeout: 3000 }),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: /^Import \d/ })).toBeNull();
      // An old trouble must not read like a new one.
      expect(screen.getByText(/^Last tried: .*\d/)).toBeInTheDocument();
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
        mount("/memories/import?tool=zep");
        await screen.findByLabelText(/^Access key/);
        return { ...calls, servers, store };
      }

      it("fills in the hosted address and hands the key over with the import only", async () => {
        const calls = await chooseService({ address: ZEP, key_required: true });
        expect(screen.getByLabelText<HTMLInputElement>(/Address of Zep/).value).toBe(ZEP);
        const check = screen.getByRole("button", { name: "Connect and read" });
        expect(check).toBeDisabled();
        const key = screen.getByLabelText<HTMLInputElement>(/^Access key/);
        expect(key.type).toBe("password");
        fireEvent.change(key, { target: { value: "k3y" } });
        fireEvent.click(check);
        expect(await screen.findByText("4 of 9")).toBeTruthy();
        expect(calls.create).toHaveBeenCalledExactlyOnceWith("notes", {
          source: "zep",
          address: ZEP,
          access_key: "k3y",
        });
        expect(calls.servers).not.toHaveBeenCalled();
        expect(calls.store).not.toHaveBeenCalled();
      });

      it("reads on with a new key when the old one ran out", async () => {
        setLanguages(["en-US"]);
        const calls = live();
        calls.set({
          source: "zep",
          server: ZEP,
          state: "open",
          staged: false,
          keyed: true,
          error: "The tool refused the access key.",
          preview_counts: null,
        });
        const replace = vi
          .spyOn(api, "replaceImportKey")
          .mockImplementation(async () => calls.set({}));
        mount("/memories/import?job=j1");
        const key = await screen.findByLabelText<HTMLInputElement>(/^New access key/);
        expect(key.type).toBe("password");
        fireEvent.change(key, { target: { value: " second " } });
        fireEvent.click(screen.getByRole("button", { name: "Read again" }));
        await waitFor(() => expect(calls.preview).toHaveBeenCalledOnce());
        expect(replace).toHaveBeenCalledExactlyOnceWith("j1", "second");
        expect(calls.create).not.toHaveBeenCalled();
      });

      it("asks for the address of a service without a hosted one, the key being optional", async () => {
        const calls = await chooseService({ address: "", key_required: false });
        const check = screen.getByRole("button", { name: "Connect and read" });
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
