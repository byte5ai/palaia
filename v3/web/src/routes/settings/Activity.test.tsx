import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminJournalEntry } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { Activity } from "./Activity";
import { argumentsLine, toolLabel } from "./activityFormat";

const ENTRY: AdminJournalEntry = {
  id: 2,
  at: "2026-12-09T10:00:00Z",
  tool: "palaia_secret_set",
  connection: {
    kind: "token",
    id: "k1",
    name: "Claude Code",
    profile: "default",
    via_cloud_entry: true,
  },
  arguments: { name: "api-key", value: "[hidden]" },
  outcome: "done",
  message: "Done.",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Settings › Activity (SPEC-703)", () => {
  it("lists who called which tool, with secrets as the journal hid them", async () => {
    vi.spyOn(api, "adminJournal").mockResolvedValue({
      entries: [ENTRY, { ...ENTRY, id: 1, tool: "palaia_restart", arguments: {}, outcome: "preview" }],
      next_before: null,
    });
    render(
      <MemoryRouter>
        <Activity />
      </MemoryRouter>,
    );
    expect(await screen.findByText("secret set")).toBeInTheDocument();
    expect(screen.getByText("restart")).toBeInTheDocument();
    expect(screen.getByText("Asked first")).toBeInTheDocument();
    expect(document.body.textContent).toContain("Claude Code, tool set default, over the internet");
    expect(document.body.textContent).toContain("value: [hidden]");
  });

  it("says so when nothing happened yet", async () => {
    vi.spyOn(api, "adminJournal").mockResolvedValue({ entries: [], next_before: null });
    render(
      <MemoryRouter>
        <Activity />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/no ai app has managed palaia/i)).toBeInTheDocument();
  });

  it("formats tools and arguments plainly", () => {
    expect(toolLabel("palaia_update_install")).toBe("update install");
    expect(argumentsLine({ key: "mode", value: true })).toBe("key: mode · value: true");
  });
});
