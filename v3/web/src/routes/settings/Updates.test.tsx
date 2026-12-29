/**
 * Settings › Updates (SPEC-501 amendment 2026-12-09): the channel choice,
 * "Check now", "Update now" only with a host updater, the instructions
 * without one, and following an update through the hub's restart to its
 * result.
 */
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type { UpdateCheckResponse, UpdateStatus } from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { BrowserLocaleProvider } from "../../lib/LocaleProvider";
import { __version__ } from "../../version";
import { Updates } from "./Updates";
import { updatesMessages } from "./Updates.messages";

const STATUS: UpdateStatus = {
  current_version: __version__,
  update_channel: "stable",
  image_channel: "stable",
  deployment: "unknown",
  updater: null,
  pending: null,
  last_run: null,
};

const UP_TO_DATE: UpdateCheckResponse = {
  state: "up_to_date",
  channel: "stable",
  image_channel: "stable",
  current_version: __version__,
  latest_version: __version__,
  latest_tag: "stable",
  checked_at: 0,
  deployment: "unknown",
  reason: null,
  guidance: {
    kind: "link",
    message:
      "palaia doesn't know how it was installed here, so it can't show you the one command for it. The update guide shows the steps for each way to install palaia.",
    commands: [],
    docs_url: "https://palaia.byte5.ai/docs/install/#later-updating",
    windows_commands: [],
  },
  updater_present: false,
};

const AVAILABLE: UpdateCheckResponse = {
  ...UP_TO_DATE,
  state: "update_available",
  latest_version: "9.0.0",
};

function setLanguages(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

function mount() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <Updates />
      </ToastProvider>
    </MemoryRouter>,
    { wrapper: BrowserLocaleProvider },
  );
}

beforeEach(() => setLanguages(["en-US"]));

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Settings › Updates", () => {
  it("shows the running version, the image's channel and 'Releases only' by default", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue({ ...STATUS, image_channel: "beta" });
    vi.spyOn(api, "updateCheck").mockResolvedValue(UP_TO_DATE);

    mount();

    expect(await screen.findByText(`palaia ${__version__}`)).toBeInTheDocument();
    expect(screen.getByText("This install came from a test version.")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Releases only" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(screen.getByRole("radio", { name: "Test versions too" })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    expect(await screen.findByText("Up to date")).toBeInTheDocument();
  });

  it("switching to test versions saves the choice and checks again", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    const check = vi.spyOn(api, "updateCheck").mockResolvedValue(UP_TO_DATE);
    const save = vi
      .spyOn(api, "setUpdateChannel")
      .mockResolvedValue({ ...STATUS, update_channel: "beta" });

    mount();
    await screen.findByText("Up to date");
    check.mockResolvedValue({ ...AVAILABLE, channel: "beta", latest_tag: "beta" });
    fireEvent.click(screen.getByRole("radio", { name: "Test versions too" }));

    await waitFor(() => expect(save).toHaveBeenCalledWith("beta"));
    expect(await screen.findByText("Version 9.0.0 is available (a test version).")).toBeInTheDocument();
    expect(check).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("radio", { name: "Test versions too" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
  });

  it("'Check now' asks again", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    const check = vi.spyOn(api, "updateCheck").mockResolvedValue(UP_TO_DATE);

    mount();
    await screen.findByText("Up to date");
    check.mockResolvedValue(AVAILABLE);
    fireEvent.click(screen.getByRole("button", { name: "Check now" }));

    expect(await screen.findByText("Version 9.0.0 is available.")).toBeInTheDocument();
    expect(check).toHaveBeenCalledTimes(2);
  });

  it("without an updater shows the one command with a copy button, never 'Update now'", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue({ ...STATUS, deployment: "installer" });
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...AVAILABLE,
      deployment: "installer",
      guidance: {
        kind: "command",
        message:
          "Run this command once on your palaia server. It installs version 9.0.0 and the update button.",
        commands: ["curl -fsSL https://get.palaia.ai | sh"],
        docs_url: "https://palaia.byte5.ai/docs/install/#later-updating",
        windows_commands: [],
      },
    });
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    mount();

    expect(await screen.findByText("How to update")).toBeInTheDocument();
    expect(screen.getByText(/Run this command once on your palaia server/)).toBeInTheDocument();
    expect(screen.getByText("curl -fsSL https://get.palaia.ai | sh").tagName).toBe("CODE");
    expect(screen.queryByRole("button", { name: "Update now" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy the command" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("curl -fsSL https://get.palaia.ai | sh"));
    expect(screen.getByRole("link", { name: "More in the update guide" })).toHaveAttribute(
      "href",
      "https://palaia.byte5.ai/docs/install/#later-updating",
    );
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  });

  it("a compose install shows the command for Windows under its own heading", async () => {
    const windows =
      "$p = @(docker compose config --images | Where-Object { $_ -like 'x:*' }); docker compose pull";
    vi.spyOn(api, "updateStatus").mockResolvedValue({ ...STATUS, deployment: "compose" });
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...AVAILABLE,
      deployment: "compose",
      guidance: {
        kind: "command",
        message: "Run this command in the folder with your compose file.",
        commands: ["sed -i.bak docker-compose.yml && docker compose pull"],
        docs_url: "https://palaia.byte5.ai/docs/install/#later-updating",
        windows_commands: [windows],
      },
    });
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    mount();

    expect(await screen.findByText("On Windows, in PowerShell:")).toBeInTheDocument();
    expect(screen.getByText(windows).tagName).toBe("CODE");
    // One command and its Windows form, not two steps to run one after the other.
    expect(screen.getByRole("button", { name: "Copy the command" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copy step 2" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy the command for Windows" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(windows));
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  });

  it("shows the command from an older hub that sends no command for Windows", async () => {
    // Issue 1091: an open tab asking a hub rolled back to before rc18 got
    // guidance without `windows_commands`, and the page broke.
    const older = {
      kind: "command",
      message: "Run this command in the folder with your compose file.",
      commands: ["docker compose pull && docker compose up -d"],
      docs_url: "https://palaia.byte5.ai/docs/install/#later-updating",
    } as unknown as UpdateCheckResponse["guidance"];
    vi.spyOn(api, "updateStatus").mockResolvedValue({ ...STATUS, deployment: "compose" });
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...AVAILABLE,
      deployment: "compose",
      guidance: older,
    });

    mount();

    const command = await screen.findByText("docker compose pull && docker compose up -d");
    expect(command.tagName).toBe("CODE");
    expect(screen.queryByText("On Windows, in PowerShell:")).not.toBeInTheDocument();
  });

  it("without an updater on an install palaia doesn't know, links the update guide", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    vi.spyOn(api, "updateCheck").mockResolvedValue(AVAILABLE);

    mount();

    expect(await screen.findByText(/palaia doesn't know how it was installed/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the update guide" })).toHaveAttribute(
      "href",
      "https://palaia.byte5.ai/docs/install/#later-updating",
    );
    expect(screen.queryByRole("button", { name: "Copy the command" })).not.toBeInTheDocument();
  });

  it("before the first release a 'Releases only' hub says so", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...UP_TO_DATE,
      latest_version: null,
      latest_tag: null,
      reason: "no release has been published yet",
    });

    mount();

    expect(await screen.findByText(/No release has been published yet/)).toBeInTheDocument();
  });

  it("'couldn't check' is a state with the reason, not an error page", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...UP_TO_DATE,
      state: "cannot_check",
      latest_version: null,
      reason: "timed out",
    });

    mount();

    expect(await screen.findByText("Couldn't check")).toBeInTheDocument();
    expect(screen.getByText("palaia couldn't ask for updates: timed out.")).toBeInTheDocument();
  });

  it("'Update now' asks the updater, then follows the update through the restart", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const withUpdater: UpdateStatus = {
      ...STATUS,
      updater: { kind: "installer", updater_version: 1 },
    };
    const status = vi.spyOn(api, "updateStatus").mockResolvedValue(withUpdater);
    const check = vi
      .spyOn(api, "updateCheck")
      .mockResolvedValue({ ...AVAILABLE, updater_present: true });
    const install = vi
      .spyOn(api, "requestUpdateInstall")
      .mockResolvedValue({ request_id: "r1", version: "9.0.0" });

    mount();
    // Requested: waiting for the updater to pick it up.
    status.mockResolvedValue({
      ...withUpdater,
      pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: false },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Update now" }));
    await waitFor(() => expect(install).toHaveBeenCalledWith("9.0.0"));
    expect(
      await screen.findByText("Update to 9.0.0 requested. Waiting for the updater to start…"),
    ).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Updating" })).toHaveAttribute("aria-valuenow", "1");

    // Running.
    status.mockResolvedValue({
      ...withUpdater,
      pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: true },
      last_run: {
        request_id: "r1",
        state: "running",
        version: "9.0.0",
        from_version: __version__,
        message: "Downloading the new version.",
        log_tail: ["pulling"],
        started_at: "x",
        finished_at: null,
      },
    });
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();
    // A visible cue that it is moving: the step bar stands on "Installing".
    const bar = screen.getByRole("progressbar", { name: "Updating" });
    expect(bar).toHaveAttribute("aria-valuenow", "2");
    expect(bar).toHaveAttribute("aria-valuetext", "Step 2 of 3: Installing the new version");
    // The updater's own line is English whatever the dashboard language; the
    // localized line above already says the same.
    expect(screen.queryByText("Downloading the new version.")).not.toBeInTheDocument();

    // The hub is down while it restarts: that is not an error.
    status.mockRejectedValue(new TypeError("Failed to fetch"));
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText(/palaia is restarting with the new version/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Updating" })).toHaveAttribute("aria-valuenow", "3");

    // The new version answers, with the result.
    status.mockResolvedValue({
      ...withUpdater,
      current_version: "9.0.0",
      last_run: {
        request_id: "r1",
        state: "done",
        version: "9.0.0",
        from_version: __version__,
        message: "palaia 9.0.0 is running.",
        log_tail: [],
        started_at: "x",
        finished_at: "y",
      },
    });
    check.mockResolvedValue({ ...UP_TO_DATE, current_version: "9.0.0", latest_version: "9.0.0" });
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText("Updated to 9.0.0.")).toBeInTheDocument();
    expect(screen.queryByText("palaia 9.0.0 is running.")).toBeNull();
    // The dashboard in this tab is still the old one.
    expect(screen.getByText("A new version is running")).toBeInTheDocument();
    await waitFor(() => expect(check).toHaveBeenCalledTimes(2));

    // Nothing left to follow: no more status calls.
    const calls = status.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(status.mock.calls.length).toBe(calls);
  });

  it("a hub that restarts right after the request is followed, not reported as a failure", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const withUpdater: UpdateStatus = {
      ...STATUS,
      updater: { kind: "installer", updater_version: 1 },
    };
    const status = vi.spyOn(api, "updateStatus").mockResolvedValue(withUpdater);
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...AVAILABLE, updater_present: true });
    vi.spyOn(api, "requestUpdateInstall").mockResolvedValue({
      request_id: "r1",
      version: "9.0.0",
    });

    mount();
    // The request is in; the updater restarts the hub before the next call.
    status.mockRejectedValue(new TypeError("Failed to fetch"));
    fireEvent.click(await screen.findByRole("button", { name: "Update now" }));
    expect(await screen.findByText(/palaia is restarting with the new version/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    status.mockResolvedValue({
      ...withUpdater,
      current_version: "9.0.0",
      last_run: {
        request_id: "r1",
        state: "done",
        version: "9.0.0",
        from_version: __version__,
        message: "palaia 9.0.0 is running.",
        log_tail: [],
        started_at: "x",
        finished_at: "y",
      },
    });
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText("Updated to 9.0.0.")).toBeInTheDocument();
    expect(screen.queryByText("The update couldn't be started.")).not.toBeInTheDocument();
  });

  it("an update whose way back failed too names the version that answers", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue({
      ...STATUS,
      updater: { kind: "installer", updater_version: 1 },
      last_run: {
        request_id: "r1",
        state: "failed",
        version: "9.0.0",
        from_version: "8.0.0",
        message: "The new version did not start, and going back to 8.0.0 did not work either.",
        log_tail: [],
        started_at: "x",
        finished_at: "y",
      },
    });
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...AVAILABLE, updater_present: true });

    mount();

    expect(await screen.findByText("The update to 9.0.0 didn't work.")).toBeInTheDocument();
    expect(screen.getByText(`palaia ${__version__} is running now.`)).toBeInTheDocument();
    expect(screen.queryByText("palaia 8.0.0 is still running.")).not.toBeInTheDocument();
  });

  it("a failed update says so, names the version still running and keeps the log", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue({
      ...STATUS,
      updater: { kind: "pi", updater_version: 1 },
      last_run: {
        request_id: "r1",
        state: "failed",
        version: "9.0.0",
        from_version: __version__,
        message: "The new version did not start.",
        log_tail: ["health check failed"],
        started_at: "x",
        finished_at: "y",
      },
    });
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...AVAILABLE, updater_present: true });

    mount();

    expect(await screen.findByText("The update to 9.0.0 didn't work.")).toBeInTheDocument();
    expect(screen.getByText("The new version did not start.")).toBeInTheDocument();
    expect(screen.getByText(`palaia ${__version__} is still running.`)).toBeInTheDocument();
    expect(screen.getByText("Show the last log lines")).toBeInTheDocument();
    expect(screen.getByText("health check failed")).toBeInTheDocument();
  });

  it("a refused request explains why in plain words", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue({
      ...STATUS,
      updater: { kind: "installer", updater_version: 1 },
    });
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...AVAILABLE, updater_present: true });
    vi.spyOn(api, "requestUpdateInstall").mockRejectedValue(
      new ApiError("/api/update/install", 409, {
        detail: { code: "already_running", message: "An update is running right now." },
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Update now" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("An update is already under way.");
  });

  it("speaks German to a German browser", async () => {
    setLanguages(["de-DE", "en"]);
    vi.spyOn(api, "updateStatus").mockResolvedValue({
      ...STATUS,
      updater: { kind: "installer", updater_version: 1 },
    });
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...AVAILABLE, updater_present: true });

    mount();

    expect(await screen.findByRole("button", { name: "Jetzt aktualisieren" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Nur Releases" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Auch Testversionen" })).toBeInTheDocument();
    expect(screen.getByText("Version 9.0.0 ist verfügbar.")).toBeInTheDocument();
  });

  it("can't load: says so and retries", async () => {
    const status = vi.spyOn(api, "updateStatus").mockRejectedValue(new TypeError("offline"));
    vi.spyOn(api, "updateCheck").mockResolvedValue(UP_TO_DATE);

    mount();
    expect(await screen.findByText("Couldn't load the update settings")).toBeInTheDocument();

    status.mockResolvedValue(STATUS);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(`palaia ${__version__}`)).toBeInTheDocument();
  });
});

/**
 * SPEC-501 acceptance: "jargon lint on all new user-facing copy" (system.md
 * §3 rule 0) — every text of this page, in both languages, with sample
 * values filled in. What the hub or its updater sends (reasons, messages,
 * log lines) is theirs and not part of this catalog.
 */
describe("Settings › Updates copy — no jargon", () => {
  const BANNED = [
    /\bghcr\b/i,
    /\boci\b/i,
    /\bapi\b/i,
    /\bjson\b/i,
    /\bmanifest\b/i,
    /\bdigest\b/i,
    /\bregistry\b/i,
    /\bannotation\b/i,
    /\bhttp\b/i,
    /\bsemver\b/i,
    /\bchannel\b/i,
    /\btag\b/i,
    /\bimage\b/i,
    /\bcontainer\b/i,
    /\bstable\b/i,
    /\bbeta\b/i,
    /\bsystemd\b/i,
  ];

  for (const locale of ["en", "de"] as const) {
    it(`no ${locale} text uses registry or protocol words`, () => {
      const catalog = updatesMessages.byLocale[locale] as Record<string, unknown>;
      for (const [key, value] of Object.entries(catalog)) {
        const text =
          typeof value === "function"
            ? String((value as (...args: unknown[]) => unknown)("9.0.0", true))
            : String(value);
        for (const pattern of BANNED) {
          expect(text, `${locale}.${key}`).not.toMatch(pattern);
        }
      }
    });
  }
});
