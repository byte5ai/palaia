import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { UpdateCheckResponse, UpdateGuidance, UpdateStatus } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { BrowserLocaleProvider } from "../lib/LocaleProvider";
import { __version__ } from "../version";
import { UpdateBanner } from "./UpdateBanner";

function mount(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider>
        <UpdateBanner />
      </ToastProvider>
    </MemoryRouter>,
    { wrapper: BrowserLocaleProvider },
  );
}

const GUIDE = "https://palaia.byte5.ai/docs/install/#later-updating";

/** What the hub sends per kind of install (`palaia_hub.update.update_guidance`,
 * issue 822), for an offer of 9.0.0. */
const GUIDANCE: Record<"installer" | "pi" | "docker" | "compose" | "umbrel" | "unknown", UpdateGuidance> = {
  installer: {
    kind: "command",
    message:
      "Run this command once on your palaia server. It installs version 9.0.0 and the update button. Your data, name, ports and cloud access stay. After that, palaia updates with one click in Settings › Updates.",
    commands: ["curl -fsSL https://get.palaia.ai | sh"],
    docs_url: GUIDE,
    windows_commands: [],
  },
  pi: {
    kind: "command",
    message:
      "Log in on your Raspberry Pi, with a keyboard and screen or over SSH, and run this command once. It downloads version 9.0.0, restarts palaia with it and turns the update button back on. Your data stays.",
    commands: [
      "sudo docker pull ghcr.io/byte5ai/palaia:9.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:9.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup",
    ],
    docs_url: GUIDE,
    windows_commands: [],
  },
  docker: {
    kind: "command",
    message:
      "Run these on the computer palaia runs on, one after the other. The first downloads version 9.0.0. Run the second only once that worked: it removes the old palaia and starts the new one with the install guide's commands. Your data stays in the palaia_home volume. If you changed a name or port in those commands when you installed palaia, change it here the same way.",
    commands: [
      "docker pull ghcr.io/byte5ai/palaia:stable",
      "docker rm -f palaia palaia-addons\ndocker run -d --name palaia -p 8420:8420 -e PALAIA_INSTALL=docker ghcr.io/byte5ai/palaia:stable\ndocker run -d --name palaia-addons --entrypoint palaia ghcr.io/byte5ai/palaia:stable supervisor",
    ],
    docs_url: GUIDE,
    windows_commands: [],
  },
  compose: {
    kind: "command",
    message:
      "Run this command in the folder with your compose file. It first changes docker-compose.yml to get version 9.0.0 (the old file stays as docker-compose.yml.bak), then downloads it and restarts palaia with it. Your data stays.",
    commands: [
      "sed -i.bak -E 's#(ghcr\\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\\1:stable#' docker-compose.yml && docker compose pull && docker compose up -d",
    ],
    docs_url: GUIDE,
    windows_commands: [],
  },
  umbrel: {
    kind: "store",
    message:
      "Umbrel updates palaia for you: open Umbrel, where you installed palaia, and install the update there. Your data stays.",
    commands: [],
    docs_url: GUIDE,
    windows_commands: [],
  },
  unknown: {
    kind: "link",
    message:
      "palaia doesn't know how it was installed here, so it can't show you the one command for it. The update guide shows the steps for each way to install palaia.",
    commands: [],
    docs_url: GUIDE,
    windows_commands: [],
  },
};

const STATUS: UpdateStatus = {
  current_version: __version__,
  update_channel: "stable",
  image_channel: "stable",
  deployment: "installer",
  updater: null,
  pending: null,
  last_run: null,
};

const WITH_UPDATER: UpdateStatus = { ...STATUS, updater: { kind: "installer", updater_version: 1 } };

const OFFER: UpdateCheckResponse = {
  state: "update_available",
  channel: "stable",
  image_channel: "stable",
  current_version: __version__,
  latest_version: "9.0.0",
  latest_tag: "stable",
  updater_present: false,
  checked_at: 0,
  deployment: "installer",
  reason: null,
  guidance: GUIDANCE.installer,
};

function offer(kind: keyof typeof GUIDANCE, extra: Partial<UpdateCheckResponse> = {}) {
  vi.spyOn(api, "updateStatus").mockResolvedValue({ ...STATUS, deployment: kind });
  vi.spyOn(api, "updateCheck").mockResolvedValue({
    ...OFFER,
    deployment: kind,
    guidance: GUIDANCE[kind],
    ...extra,
  });
}

function banner(): HTMLElement {
  const element = document.querySelector<HTMLElement>(".update-banner");
  if (!element) throw new Error("no banner");
  return element;
}

beforeEach(() => {
  Object.defineProperty(navigator, "languages", { value: ["en-US"], configurable: true });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  window.localStorage.clear();
  Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
});

describe("UpdateBanner", () => {
  it("offers to reload when the hub was updated elsewhere, before any other offer", async () => {
    offer("installer");
    render(
      <MemoryRouter>
        <ToastProvider>
          <UpdateBanner newVersionRuns />
        </ToastProvider>
      </MemoryRouter>,
      { wrapper: BrowserLocaleProvider },
    );
    await waitFor(() => expect(api.updateCheck).toHaveBeenCalled());
    expect(await screen.findByText("A new version is running")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("renders nothing while the check has not resolved yet", () => {
    vi.spyOn(api, "updateStatus").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "updateCheck").mockReturnValue(new Promise(() => {}));

    mount();

    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("renders nothing when the hub is already up to date", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...OFFER,
      state: "up_to_date",
      latest_version: __version__,
    });

    mount();

    await waitFor(() => expect(api.updateCheck).toHaveBeenCalled());
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("renders nothing when the hub could not check", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(STATUS);
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...OFFER,
      state: "cannot_check",
      latest_version: null,
      reason: "network error",
    });

    mount();

    await waitFor(() => expect(api.updateCheck).toHaveBeenCalled());
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("never offers an update without a version to install", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
    vi.spyOn(api, "updateCheck").mockResolvedValue({
      ...OFFER,
      latest_version: null,
      updater_present: true,
    });

    mount();

    await waitFor(() => expect(api.updateCheck).toHaveBeenCalled());
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("stays away from Settings › Updates, which is the banner there", async () => {
    offer("installer");

    mount("/settings/updates");

    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
    expect(api.updateCheck).not.toHaveBeenCalled();
  });

  describe("with the update button on this install", () => {
    it("has 'Update now' itself, and it starts the update", async () => {
      vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      vi.spyOn(api, "updateCheck").mockResolvedValue({
        ...OFFER,
        latest_version: "9.0.0-rc1",
        latest_tag: "beta",
        updater_present: true,
      });
      const install = vi
        .spyOn(api, "requestUpdateInstall")
        .mockResolvedValue({ request_id: "r1", version: "9.0.0-rc1" });

      mount();

      const button = await screen.findByRole("button", { name: "Update now" });
      expect(screen.getByText(/→ 9\.0\.0-rc1 \(a test version\)/)).toBeInTheDocument();
      expect(screen.getByText(/your memories, settings and connections stay/)).toBeInTheDocument();
      // No detour and no command: the button does it.
      expect(screen.queryByRole("link", { name: "Details" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /copy/i })).not.toBeInTheDocument();

      fireEvent.click(button);
      await waitFor(() => expect(install).toHaveBeenCalledWith("9.0.0-rc1"));
    });

    it("follows the update through palaia's restart to the reload, as Settings › Updates does", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      const check = vi
        .spyOn(api, "updateCheck")
        .mockResolvedValue({ ...OFFER, updater_present: true });
      vi.spyOn(api, "requestUpdateInstall").mockResolvedValue({
        request_id: "r1",
        version: "9.0.0",
      });

      mount();
      status.mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: false },
      });
      fireEvent.click(await screen.findByRole("button", { name: "Update now" }));
      expect(
        await screen.findByText("Update to 9.0.0 requested. Waiting for the updater to start…"),
      ).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Show progress" })).toHaveAttribute(
        "href",
        "/settings/updates",
      );

      status.mockRejectedValue(new TypeError("Failed to fetch"));
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText(/palaia is restarting with the new version/)).toBeInTheDocument();

      status.mockResolvedValue({
        ...WITH_UPDATER,
        current_version: "9.0.0",
        last_run: {
          request_id: "r1",
          state: "done",
          version: "9.0.0",
          from_version: __version__,
          message: "palaia was updated.",
          log_tail: [],
          started_at: "x",
          finished_at: "y",
        },
      });
      check.mockResolvedValue({ ...OFFER, state: "up_to_date", current_version: "9.0.0" });
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText("Updated to 9.0.0.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    });

    it("a failed update says so and which version still runs", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: true },
      });
      vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });

      mount();
      expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();

      status.mockResolvedValue({
        ...WITH_UPDATER,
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
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText("The update to 9.0.0 didn't work.")).toBeInTheDocument();
      expect(screen.getByText(`palaia ${__version__} is still running.`)).toBeInTheDocument();
    });

    it("after a failed way back too it names the version that answers", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: true },
      });
      vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });

      mount();
      expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();

      status.mockResolvedValue({
        ...WITH_UPDATER,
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
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText("The update to 9.0.0 didn't work.")).toBeInTheDocument();
      expect(screen.getByText(`palaia ${__version__} is running now.`)).toBeInTheDocument();
      expect(screen.queryByText("palaia 8.0.0 is still running.")).not.toBeInTheDocument();
    });

    it("a refused request explains why in plain words", async () => {
      vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });
      vi.spyOn(api, "requestUpdateInstall").mockRejectedValue(
        new ApiError("/api/update/install", 409, {
          detail: { code: "already_running", message: "An update is running right now." },
        }),
      );

      mount();
      fireEvent.click(await screen.findByRole("button", { name: "Update now" }));

      expect(await screen.findByRole("alert")).toHaveTextContent("An update is already under way.");
    });

    it("when the offer moved on, it checks again and offers the version there is now", async () => {
      vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      const check = vi
        .spyOn(api, "updateCheck")
        .mockResolvedValue({ ...OFFER, updater_present: true });
      const install = vi
        .spyOn(api, "requestUpdateInstall")
        .mockRejectedValueOnce(
          new ApiError("/api/update/install", 409, {
            detail: { code: "version_not_available", message: "9.0.0 is not on offer." },
          }),
        )
        .mockResolvedValue({ request_id: "r2", version: "9.0.1" });

      mount();
      const button = await screen.findByRole("button", { name: "Update now" });
      check.mockResolvedValue({ ...OFFER, latest_version: "9.0.1", updater_present: true });
      fireEvent.click(button);

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "That version is no longer on offer, so palaia checked again.",
      );
      expect(await screen.findByText(/→ 9\.0\.1/)).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Details" })).toHaveAttribute(
        "href",
        "/settings/updates",
      );
      fireEvent.click(screen.getByRole("button", { name: "Update now" }));
      await waitFor(() => expect(install).toHaveBeenLastCalledWith("9.0.1"));
    });

    it("an update started elsewhere is followed here once the request learns of it", async () => {
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });
      vi.spyOn(api, "requestUpdateInstall").mockRejectedValue(
        new ApiError("/api/update/install", 409, {
          detail: { code: "already_running", message: "An update is running right now." },
        }),
      );

      mount();
      const button = await screen.findByRole("button", { name: "Update now" });
      // Another tab asked for it after this one loaded.
      status.mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r9", version: "9.0.0", requested_at: "x", taken: true },
      });
      fireEvent.click(button);

      expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();
    });

    it("closing one result still shows the result of the retry", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const failed = {
        request_id: "r1",
        state: "failed" as const,
        version: "9.0.0",
        from_version: __version__,
        message: "The new version did not start.",
        log_tail: [],
        started_at: "x",
        finished_at: "y",
      };
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r1", version: "9.0.0", requested_at: "x", taken: true },
      });
      vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });
      vi.spyOn(api, "requestUpdateInstall").mockResolvedValue({
        request_id: "r2",
        version: "9.0.0",
      });

      mount();
      expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();
      status.mockResolvedValue({ ...WITH_UPDATER, last_run: failed });
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText("The update to 9.0.0 didn't work.")).toBeInTheDocument();
      fireEvent.click(within(banner()).getByRole("button", { name: "Dismiss" }));

      status.mockResolvedValue({
        ...WITH_UPDATER,
        pending: { request_id: "r2", version: "9.0.0", requested_at: "z", taken: true },
        last_run: failed,
      });
      fireEvent.click(await screen.findByRole("button", { name: "Update now" }));
      expect(await screen.findByText("Updating to 9.0.0…")).toBeInTheDocument();
      status.mockResolvedValue({
        ...WITH_UPDATER,
        current_version: "9.0.0",
        last_run: { ...failed, request_id: "r2", state: "done", message: "palaia was updated." },
      });
      await act(() => vi.advanceTimersByTimeAsync(3_000));
      expect(await screen.findByText("Updated to 9.0.0.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    });

    it("when the button turns out not to work, it shows the command instead", async () => {
      const status = vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
      const check = vi
        .spyOn(api, "updateCheck")
        .mockResolvedValue({ ...OFFER, updater_present: true });
      vi.spyOn(api, "requestUpdateInstall").mockRejectedValue(
        new ApiError("/api/update/install", 409, {
          detail: { code: "no_updater", message: "no updater" },
        }),
      );

      mount();
      status.mockResolvedValue(STATUS);
      check.mockResolvedValue(OFFER);
      fireEvent.click(await screen.findByRole("button", { name: "Update now" }));

      expect(await screen.findByText("curl -fsSL https://get.palaia.ai | sh")).toBeInTheDocument();
      expect(screen.getByRole("alert")).toHaveTextContent("Use the command shown instead.");
      expect(screen.queryByRole("button", { name: "Update now" })).not.toBeInTheDocument();
    });
  });

  describe("without the update button", () => {
    it("an installer install gets the one install line with a copy button", async () => {
      offer("installer");
      const writeText = vi.fn(() => Promise.resolve());
      Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
      Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

      mount();

      expect(await screen.findByText("Update available")).toBeInTheDocument();
      expect(screen.getByText(/Run this command once on your palaia server/)).toBeInTheDocument();
      const code = within(banner()).getByText("curl -fsSL https://get.palaia.ai | sh");
      expect(code.tagName).toBe("CODE");
      expect(screen.queryByRole("button", { name: "Update now" })).not.toBeInTheDocument();

      fireEvent.click(within(banner()).getByRole("button", { name: "Copy the command" }));
      await waitFor(() =>
        expect(writeText).toHaveBeenCalledWith("curl -fsSL https://get.palaia.ai | sh"),
      );
      expect(await screen.findByText("Command copied.")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Details" })).toHaveAttribute(
        "href",
        "/settings/updates",
      );
    });

    it("a Raspberry Pi gets its one command", async () => {
      offer("pi");

      mount();

      expect(await screen.findByText(/Log in on your Raspberry Pi/)).toBeInTheDocument();
      expect(within(banner()).getByText(GUIDANCE.pi.commands[0])).toBeInTheDocument();
      expect(within(banner()).getByRole("button", { name: "Copy the command" })).toBeInTheDocument();
    });

    it("several commands are steps, each copied on its own (issue 881)", async () => {
      offer("docker");
      const writeText = vi.fn(() => Promise.resolve());
      Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
      Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

      mount();

      await screen.findByText(/Your data stays in the palaia_home volume/);
      // The download is a step of its own: pasting the rest with it would
      // remove palaia although the download failed.
      expect(
        within(banner()).queryByRole("button", { name: "Copy the command" }),
      ).not.toBeInTheDocument();
      const steps = within(banner()).getAllByRole("listitem");
      expect(steps.map((step) => step.querySelector("code")?.textContent)).toEqual(
        GUIDANCE.docker.commands,
      );
      fireEvent.click(within(banner()).getByRole("button", { name: "Copy step 1" }));
      await waitFor(() => expect(writeText).toHaveBeenCalledWith(GUIDANCE.docker.commands[0]));
      fireEvent.click(within(banner()).getByRole("button", { name: "Copy step 2" }));
      await waitFor(() => expect(writeText).toHaveBeenLastCalledWith(GUIDANCE.docker.commands[1]));
    });

    it("a compose install gets its one line", async () => {
      offer("compose");

      mount();

      expect(await screen.findByText(/in the folder with your compose file/)).toBeInTheDocument();
      expect(within(banner()).getByText(GUIDANCE.compose.commands[0])).toBeInTheDocument();
      expect(within(banner()).getByRole("button", { name: "Copy the command" })).toBeInTheDocument();
    });

    it("an app store install is pointed at the store by name, with no command", async () => {
      offer("umbrel");

      mount();

      expect(await screen.findByText(/open Umbrel, where you installed palaia/)).toBeInTheDocument();
      expect(within(banner()).queryByRole("button", { name: "Copy the command" })).toBeNull();
    });

    it("an install palaia doesn't know links the update guide", async () => {
      offer("unknown");

      mount();

      expect(await screen.findByText(/palaia doesn't know how it was installed/)).toBeInTheDocument();
      const guide = within(banner()).getByRole("link", { name: "Open the update guide" });
      expect(guide).toHaveAttribute("href", GUIDE);
      expect(within(banner()).queryByRole("button", { name: "Copy the command" })).toBeNull();
    });
  });

  it("dismissing hides the banner and remembers the version across a remount", async () => {
    offer("installer");

    const { unmount } = mount();
    await screen.findByText("Update available");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));

    await waitFor(() => expect(screen.queryByText("Update available")).not.toBeInTheDocument());
    unmount();

    offer("installer");
    mount();
    await waitFor(() => expect(api.updateCheck).toHaveBeenCalled());
    expect(screen.queryByText("Update available")).not.toBeInTheDocument();
  });

  it("a newer version after a dismissal shows the banner again", async () => {
    offer("installer");
    const { unmount } = mount();
    await screen.findByText("Update available");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByText("Update available")).not.toBeInTheDocument());
    unmount();

    offer("installer", { latest_version: "9.1.0" });
    mount();

    expect(await screen.findByText(/→ 9\.1\.0/)).toBeInTheDocument();
  });

  it("speaks German to a German browser", async () => {
    Object.defineProperty(navigator, "languages", { value: ["de-DE"], configurable: true });
    vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });

    mount();

    expect(await screen.findByRole("button", { name: "Jetzt aktualisieren" })).toBeInTheDocument();
    expect(screen.getByText("Update verfügbar")).toBeInTheDocument();
  });
});

/**
 * Issue 822 and system.md §3 rule 0: the banner's words carry no Docker,
 * registry or protocol jargon — "pull the new image for your channel and
 * recreate the container" was the text that told a user nothing. Commands
 * are shown as commands (in `code`), never as prose.
 */
describe("UpdateBanner copy — no jargon (system.md §3 rule 0)", () => {
  const BANNED = [
    /recreat/i,
    /\bpull\b/i,
    /\bimage\b/i,
    /\bcontainer\b/i,
    /\bchannel\b/i,
    /how you started it/i,
    /\bghcr\b/i,
    /\boci\b/i,
    /\bapi\b/i,
    /\bjson\b/i,
    /\bmanifest\b/i,
    /\bdigest\b/i,
    /\bregistry\b/i,
    /\bannotation\b/i,
    /\bhttp\b/i,
  ];

  function prose(): string {
    const copy = banner().cloneNode(true) as HTMLElement;
    copy.querySelectorAll("code").forEach((code) => code.remove());
    return copy.textContent ?? "";
  }

  for (const kind of ["installer", "pi", "docker", "compose", "umbrel", "unknown"] as const) {
    it(`${kind}: no jargon around the command, and an action to take`, async () => {
      offer(kind);

      mount();
      await screen.findByText("Update available");

      for (const pattern of BANNED) expect(prose()).not.toMatch(pattern);
      const actions = [
        within(banner()).queryByRole("button", { name: "Copy the command" }),
        within(banner()).queryByRole("button", { name: "Copy step 1" }),
        within(banner()).queryByRole("link", { name: "Open the update guide" }),
        GUIDANCE[kind].kind === "store" ? within(banner()).queryByText(/Umbrel/) : null,
      ].filter(Boolean);
      expect(actions).toHaveLength(1);
    });
  }

  it("with the update button: no jargon and the one button", async () => {
    vi.spyOn(api, "updateStatus").mockResolvedValue(WITH_UPDATER);
    vi.spyOn(api, "updateCheck").mockResolvedValue({ ...OFFER, updater_present: true });

    mount();
    await screen.findByRole("button", { name: "Update now" });

    for (const pattern of BANNED) expect(prose()).not.toMatch(pattern);
  });
});
