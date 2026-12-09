import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../lib/api/client";
import { AddonScreen } from "./AddonScreen";
import { addonScreenMessages, closeReason } from "./AddonScreen.messages";

const rfb = vi.hoisted(() => ({
  instances: [] as { target: HTMLElement; channel: unknown; disconnect: () => void }[],
}));

vi.mock("@novnc/novnc", () => ({
  default: class {
    scaleViewport = false;
    resizeSession = false;
    focusOnClick = false;
    disconnect = vi.fn();
    constructor(target: HTMLElement, channel: unknown) {
      rfb.instances.push({ target, channel, disconnect: this.disconnect });
    }
    addEventListener() {}
    focus() {}
  },
}));

class FakeSocket extends EventTarget {
  static opened: string[] = [];
  url: string;
  constructor(url: string) {
    super();
    this.url = url;
    FakeSocket.opened.push(url);
  }
}

function mount() {
  return render(
    <MemoryRouter initialEntries={["/add-ons/palaia-browser/screen"]}>
      <Routes>
        <Route path="/add-ons/:key/screen" element={<AddonScreen />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  rfb.instances.length = 0;
  FakeSocket.opened.length = 0;
});

describe("AddonScreen (issue 493)", () => {
  it("opens the screen's WebSocket with a ticket fetched for that path", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const ticketSpy = vi
      .spyOn(api, "issueWebSocketTicket")
      .mockResolvedValue({ ticket: "t-1", expires_in: 30 });

    mount();

    await waitFor(() => expect(rfb.instances).toHaveLength(1));
    expect(ticketSpy).toHaveBeenCalledWith("/api/market/installed/palaia-browser/screen");
    expect(FakeSocket.opened).toEqual([
      `ws://${window.location.host}/api/market/installed/palaia-browser/screen?ticket=t-1`,
    ]);
    expect(rfb.instances[0].channel).toBeInstanceOf(FakeSocket);
  });

  it("says why when the hub refuses the ticket", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "issueWebSocketTicket").mockRejectedValue(new Error("Please sign in."));

    mount();

    expect(await screen.findByText("The screen is not connected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect again" })).toBeInTheDocument();
    expect(FakeSocket.opened).toEqual([]);
  });

  it("names the hub's reason for closing, or a plain one", () => {
    const t = addonScreenMessages.byLocale.en;
    expect(closeReason({ code: 4404, reason: "Browser has no screen.", wasClean: true }, t)).toBe(
      "Browser has no screen.",
    );
    expect(closeReason({ code: 4401, reason: "", wasClean: false }, t)).toMatch(/sign in/i);
    expect(closeReason({ code: 1006, reason: "", wasClean: false }, t)).toMatch(
      /add-on is running/,
    );
  });
});
