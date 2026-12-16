import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../lib/api/client";
import * as download from "../lib/download";
import { SkillPanel } from "./SkillPanel";
import { ToastProvider } from "./Toast";

function mount(clientId: string, clientName = "Test Client") {
  return render(
    <ToastProvider>
      <SkillPanel clientId={clientId} clientName={clientName} />
    </ToastProvider>,
  );
}

function disclosure(summary: string): HTMLDetailsElement {
  return screen.getByText(summary, { selector: "summary" }).closest("details")!;
}

describe("SkillPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("recommends the palaia skill, collapsed, with install steps for an app that loads skills", () => {
    mount("claude-code-cli", "Claude Code CLI");

    expect(screen.getByText("Recommended: install the palaia skill")).toBeInTheDocument();
    expect(
      screen.getByText("Teaches Claude Code CLI to look things up before answering and to save decisions."),
    ).toBeInTheDocument();
    const install = disclosure("Install skill");
    expect(install.open).toBe(false);
    expect(install).toHaveTextContent("palaia-memory");
    expect(install).toHaveTextContent("/plugin marketplace add byte5ai/palaia");
    expect(install).toHaveTextContent("claude plugin install palaia@palaia");
  });

  it("puts the other skills under More skills", () => {
    mount("claude-code-cli");

    const more = disclosure("More skills");
    expect(more.open).toBe(false);
    expect(more).toHaveTextContent("palaia-capture");
    expect(more).toHaveTextContent("palaia-messenger");
    expect(more).toHaveTextContent("palaia-migrate");
    expect(more).not.toHaveTextContent("palaia-memory");
    expect(screen.getAllByRole("link", { name: /download skill\.md/i })).toHaveLength(4);
  });

  it("keeps the skill's real text, frontmatter and all, one click away", () => {
    mount("claude-code-cli");

    expect(screen.getAllByText("Show the skill text", { selector: "summary" })).toHaveLength(4);
    expect(screen.getByText(/name: palaia-memory/)).toBeInTheDocument();
  });

  it("explains itself instead of offering a download an app cannot use", () => {
    mount("lm-studio", "LM Studio");

    expect(screen.getByText("Not available")).toBeInTheDocument();
    expect(screen.getByText(/not a skill loader/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /download skill\.md/i })).toBeNull();
    expect(screen.queryByText("palaia-memory")).toBeNull();
  });

  it("is honest about an app whose skill support is unverified", () => {
    mount("generic", "Any other AI app");

    expect(screen.getByText(/if your tool reads skill\.md folders/i)).toBeInTheDocument();
    // Unverified is not unsupported: the files are still offered.
    expect(screen.getAllByRole("link", { name: /download skill\.md/i })).toHaveLength(4);
  });

  it("hands a Claude app the ZIP its skill upload takes, made by the hub (issue 1074)", async () => {
    const blob = new Blob(["zip"], { type: "application/zip" });
    const fetchFile = vi
      .spyOn(api, "downloadFile")
      .mockResolvedValue({ blob, filename: "palaia-memory.zip" });
    const save = vi.spyOn(download, "saveBlob").mockImplementation(() => {});
    mount("claude-ai", "Claude");

    expect(screen.queryByRole("link", { name: /download skill\.md/i })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Download ZIP" })).toHaveLength(4);
    fireEvent.click(screen.getAllByRole("button", { name: "Download ZIP" })[0]!);

    await waitFor(() => expect(save).toHaveBeenCalledWith(blob, "palaia-memory.zip"));
    expect(fetchFile).toHaveBeenCalledWith("/api/connect/skills/palaia-memory.zip");
  });

  it("says why a ZIP did not come instead of failing silently", async () => {
    vi.spyOn(api, "downloadFile").mockRejectedValue(
      new ApiError("/api/connect/skills/palaia-memory.zip", 404, {
        detail: "palaia has no skill named 'palaia-memory'.",
      }),
    );
    const save = vi.spyOn(download, "saveBlob").mockImplementation(() => {});
    mount("claude-desktop", "Claude Desktop");

    fireEvent.click(screen.getAllByRole("button", { name: "Download ZIP" })[0]!);

    expect(await screen.findByText(/no skill named/i)).toBeInTheDocument();
    expect(save).not.toHaveBeenCalled();
  });
});
