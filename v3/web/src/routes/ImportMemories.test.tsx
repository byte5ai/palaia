import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ImportReport, ImportSources, VaultSummary } from "../lib/api/client";
import { ApiError, api, ImportInterruptedError } from "../lib/api/client";
import { ImportMemories } from "./ImportMemories";

const WORK: VaultSummary = { key: "work", purpose: "Work.", path: "/w", writable: true, note_count: 3 };
const ARCHIVE: VaultSummary = { key: "old", purpose: null, path: "/o", writable: false, note_count: 9 };
const NOTES: VaultSummary = { key: "notes", purpose: null, path: "/n", writable: true, note_count: 0 };

const SOURCES: ImportSources = {
  sources: [
    { name: "v2", label: "palaia v2" },
    { name: "basic-memory", label: "basic-memory" },
  ],
  max_upload_bytes: 16 * 1024 * 1024,
};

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
    <MemoryRouter>
      <ImportMemories />
    </MemoryRouter>,
  );
}

function pick(file: File) {
  fireEvent.change(screen.getByLabelText(/export as a zip|export als zip/i), {
    target: { files: [file] },
  });
}

const ZIP = new File(["PK"], "export.zip", { type: "application/zip" });
const OTHER_ZIP = new File(["PK2"], "other.zip", { type: "application/zip" });

afterEach(() => {
  vi.restoreAllMocks();
  delete (navigator as { languages?: unknown }).languages;
});

describe("Memories › Import (issue 739)", () => {
  it("checks the zip, shows every file it can't take, and imports on the go", async () => {
    setLanguages(["en-US"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([ARCHIVE, NOTES, WORK]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    const check = vi.spyOn(api, "importPreview").mockResolvedValue(report());
    let finish: (value: ImportReport) => void = () => {};
    const apply = vi.spyOn(api, "importApply").mockImplementation((_v, _f, _c, onProgress) => {
      onProgress?.(1, 2);
      return new Promise((resolve) => {
        finish = resolve;
      });
    });

    mount();

    // Only memories palaia can write to are offered; the first is chosen.
    const memory = await screen.findByLabelText("Memory");
    expect(within(memory).getAllByRole("option").map((o) => o.textContent)).toEqual(["notes", "work"]);
    fireEvent.change(memory, { target: { value: "work" } });
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText("What an import would do")).toBeInTheDocument();
    expect(check).toHaveBeenLastCalledWith("work", ZIP, { source: "auto", filename: "export.zip" });
    expect(screen.getByText("Into “notes”, read as palaia v2. (recognised by its files)")).toBeInTheDocument();
    const facts = screen.getByText("New notes").closest("dl") as HTMLElement;
    expect(within(facts).getByText("New notes").nextSibling).toHaveTextContent("1");
    expect(within(facts).getByText("Inbox items to review").nextSibling).toHaveTextContent("1");
    expect(within(facts).getByText("Imported before").nextSibling).toHaveTextContent("1");
    expect(within(facts).getByText("Can't be imported").nextSibling).toHaveTextContent("2");
    // Every file not imported, with the reason: the source's and the runner's.
    const table = screen.getByRole("table", { name: "Not imported" });
    expect(within(table).getByText("palaia.db")).toBeInTheDocument();
    expect(within(table).getByText("non-markdown attachment")).toBeInTheDocument();
    expect(within(table).getByText("hot/c.md")).toBeInTheDocument();
    expect(within(table).getByText(/same permalink as 'hot\/a.md'/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Import 2 items" }));

    // The button counts along while the hub writes.
    expect(await screen.findByRole("button", { name: "Importing… 1 of 2" })).toBeDisabled();
    finish(report({ dry_run: false }));
    expect(await screen.findByText("2 items imported into “notes”")).toBeInTheDocument();
    expect(apply).toHaveBeenLastCalledWith(
      "work",
      ZIP,
      { source: "auto", filename: "export.zip" },
      expect.any(Function),
    );
    expect(screen.queryByText("What an import would do")).not.toBeInTheDocument();
  });

  it("drops the preview when the choice changes, so only what was checked is imported", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK, NOTES]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    vi.spyOn(api, "importPreview").mockResolvedValue(report());

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("button", { name: "Import 2 items" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Comes from"), { target: { value: "basic-memory" } });

    expect(screen.queryByRole("button", { name: /^Import \d/ })).not.toBeInTheDocument();
  });

  it("drops a check that answers after the zip changed, and imports only what was checked (issue 765)", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK, NOTES]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    let answerFirst: (value: ImportReport) => void = () => {};
    const check = vi
      .spyOn(api, "importPreview")
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            answerFirst = resolve;
          }),
      )
      .mockResolvedValueOnce(report({ created: 1, items: [report().items[0]!] }));
    const apply = vi
      .spyOn(api, "importApply")
      .mockResolvedValue(report({ dry_run: false, created: 1 }));

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    // While export.zip is being checked, the person picks another zip.
    pick(OTHER_ZIP);
    await act(async () => answerFirst(report()));

    // export.zip's late answer is not offered for other.zip, which nobody checked.
    expect(await screen.findByRole("button", { name: "Check" })).toBeEnabled();
    expect(screen.queryByText("What an import would do")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Import \d/ })).not.toBeInTheDocument();

    // Checked now, other.zip is what Import sends.
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    fireEvent.click(await screen.findByRole("button", { name: "Import 1 item" }));
    expect(await screen.findByText("1 item imported into “notes”")).toBeInTheDocument();
    expect(check).toHaveBeenLastCalledWith("work", OTHER_ZIP, {
      source: "auto",
      filename: "other.zip",
    });
    expect(apply).toHaveBeenCalledTimes(1);
    expect(apply).toHaveBeenLastCalledWith(
      "work",
      OTHER_ZIP,
      { source: "auto", filename: "other.zip" },
      expect.any(Function),
    );
  });

  it("drops a refusal that answers after the memory changed (issue 765)", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK, NOTES]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    let refuseFirst: (reason: unknown) => void = () => {};
    vi.spyOn(api, "importPreview").mockImplementationOnce(
      () =>
        new Promise((_resolve, reject) => {
          refuseFirst = reject;
        }),
    );

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    // While the zip is being checked for "work", the person picks "notes".
    fireEvent.change(screen.getByLabelText("Memory"), { target: { value: "notes" } });
    await act(async () =>
      refuseFirst(
        new ApiError("/api/vaults/work/import/preview", 409, {
          detail: "these files match several import sources equally well",
          candidates: [
            { name: "v2", label: "palaia v2" },
            { name: "basic-memory", label: "basic-memory" },
          ],
        }),
      ),
    );

    expect(await screen.findByRole("button", { name: "Check" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("asks which tool when the files fit several", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    vi.spyOn(api, "importPreview").mockRejectedValue(
      new ApiError("/api/vaults/work/import", 409, {
        detail: "these files match several import sources equally well",
        candidates: [
          { name: "v2", label: "palaia v2" },
          { name: "basic-memory", label: "basic-memory" },
        ],
      }),
    );

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "These files could come from more than one tool: palaia v2 / basic-memory. Choose the right one under “Comes from” and check again.",
    );
  });

  it("says when the import stopped half-way, so the person checks again", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    vi.spyOn(api, "importPreview").mockResolvedValue(report());
    vi.spyOn(api, "importApply").mockRejectedValue(new ImportInterruptedError(null));

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    fireEvent.click(await screen.findByRole("button", { name: "Import 2 items" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /palaia may still be importing: check again/,
    );
  });

  it("refuses a zip over the limit before sending it", async () => {
    setLanguages(["en"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([WORK]);
    vi.spyOn(api, "importSources").mockResolvedValue({ ...SOURCES, max_upload_bytes: 1 });
    const upload = vi.spyOn(api, "importPreview");

    mount();
    await screen.findByLabelText("Memory");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/over the limit of/);
    expect(upload).not.toHaveBeenCalled();
  });

  it("speaks German to a German browser, the hub's reasons as sent", async () => {
    setLanguages(["de-DE", "de"]);
    vi.spyOn(api, "listVaults").mockResolvedValue([NOTES]);
    vi.spyOn(api, "importSources").mockResolvedValue(SOURCES);
    vi.spyOn(api, "importPreview").mockResolvedValue(
      report({ created: 1, items: [report().items[0]] }),
    );

    mount();

    expect(await screen.findByRole("heading", { name: "Gedächtnis importieren" })).toBeInTheDocument();
    await screen.findByLabelText("Gedächtnis");
    pick(ZIP);
    fireEvent.click(screen.getByRole("button", { name: "Prüfen" }));
    expect(await screen.findByText("Was ein Import bewirken würde")).toBeInTheDocument();
    expect(screen.getByText("non-markdown attachment")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1 Eintrag importieren" })).toBeInTheDocument();
    await waitFor(() => expect(document.documentElement.lang).toBe("de"));
  });
});
