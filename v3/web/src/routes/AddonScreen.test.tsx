import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, type InstalledAddon } from "../lib/api/client";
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

  const browser = {
    upstream_key: "palaia-browser",
    entry_id: "palaia.browser",
    provenance: "official",
    name: "Browser",
  } as InstalledAddon;

  it("tells the managed browser's owner to sign in to websites (issue 1316)", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([browser]);
    vi.spyOn(api, "issueWebSocketTicket").mockResolvedValue({ ticket: "t-1", expires_in: 30 });

    mount();

    await waitFor(() => expect(rfb.instances).toHaveLength(1));
    expect(FakeSocket.opened).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Browser: screen" })).toBeInTheDocument();
    expect(screen.getByText(/The browser keeps the sign-in/)).toBeInTheDocument();
    expect(screen.getByRole("application", { name: "Browser screen" })).toBeInTheDocument();
  });

  it.each<[string, Partial<InstalledAddon>]>([
    ["any other add-on", { entry_id: "acme.tool", provenance: "manual", name: "Acme" }],
    ["one that only calls itself Browser", { entry_id: "acme.tool" }],
    ["one that only calls itself Phone", { entry_id: "acme.tool", name: "Phone (Beta)" }],
    ["Phone's id from another list", { entry_id: "palaia.phone", provenance: "manual" }],
  ])("shows the plain screen, without sign-in advice, for %s", async (_, other) => {
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([{ ...browser, ...other }]);
    vi.spyOn(api, "issueWebSocketTicket").mockResolvedValue({ ticket: "t-1", expires_in: 30 });

    mount();

    await waitFor(() => expect(rfb.instances).toHaveLength(1));
    expect(screen.getByText(/what the add-on shows on your server/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/sign in/i);
  });

  it("still shows the screen when the list of add-ons does not load", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.spyOn(api, "listInstalledAddons").mockRejectedValue(new Error("down"));
    vi.spyOn(api, "issueWebSocketTicket").mockResolvedValue({ ticket: "t-1", expires_in: 30 });

    mount();

    await waitFor(() => expect(rfb.instances).toHaveLength(1));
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
