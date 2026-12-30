/**
 * Issue 1316: palaia's Phone add-on in the dashboard. The add-on is played by
 * a socket that answers as the images do: 0.0.1-beta.3 with the snapshots of
 * its real controller, 0.0.1-beta.2 with a VNC greeting and a closed
 * connection as soon as it gets text (`phone/screen.py` of each).
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, type MockInstance, vi } from "vitest";

import { api, type InstalledAddon } from "../../lib/api/client";
import { LOCALES } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { AddonScreen } from "../AddonScreen";
import { CLOSE_ENDED } from "../AddonScreen.messages";
import { phoneMessages, phoneSceneMessages } from "./PhoneControls.messages";
import { PHONE_SCENES, type PhoneScene } from "./protocol";
import { snapshotOf } from "./testSnapshots";

interface Viewer {
  target: HTMLElement;
  channel: FakeSocket;
  disconnect: ReturnType<typeof vi.fn>;
  focus: ReturnType<typeof vi.fn>;
  connect: () => void;
}
const vnc = vi.hoisted(() => ({ viewers: [] as unknown[] }));
const viewers = vnc.viewers as Viewer[];

vi.mock("@novnc/novnc", () => ({
  default: class extends EventTarget {
    canvas = document.createElement("canvas");
    disconnect = vi.fn();
    focus = vi.fn(() => this.canvas.focus());
    constructor(target: HTMLElement, channel: unknown) {
      super();
      // As noVNC: a canvas that takes the keyboard but is not in the tab order.
      this.canvas.tabIndex = -1;
      target.append(this.canvas);
      vnc.viewers.push({
        target,
        channel,
        disconnect: this.disconnect,
        focus: this.focus,
        connect: () => this.dispatchEvent(new Event("connect")),
      });
    }
  },
}));

class FakeSocket extends EventTarget {
  static all: FakeSocket[] = [];
  readyState = 0;
  sent: string[] = [];
  readonly url: string;
  constructor(url: string) {
    super();
    this.url = url;
    FakeSocket.all.push(this);
  }
  send(message: string) {
    this.sent.push(message);
  }
  close() {
    this.readyState = 3;
  }
  // What the add-on's side does.
  open() {
    this.readyState = 1;
    act(() => void this.dispatchEvent(new Event("open")));
  }
  says(data: unknown) {
    act(() => void this.dispatchEvent(new MessageEvent("message", { data })));
  }
  is(scene: PhoneScene, revision: number, more?: object) {
    this.says(JSON.stringify(snapshotOf(scene, revision, more)));
  }
  ends(code: number, reason = "") {
    this.readyState = 3;
    act(
      () =>
        void this.dispatchEvent(
          Object.assign(new Event("close"), { code, reason, wasClean: code !== 1006 }),
        ),
    );
  }
  get commands() {
    return this.sent.slice(1).map((message) => JSON.parse(message) as unknown);
  }
}

const GREETING = new TextEncoder().encode("RFB 003.008\n").buffer;
const en = phoneMessages.byLocale.en;
const scenes = phoneSceneMessages.byLocale.en;

const phone = {
  upstream_key: "palaia-phone",
  entry_id: "palaia.phone",
  provenance: "official",
  name: "Phone (Beta)",
} as InstalledAddon;

function mount(locale: (typeof LOCALES)[number] = "en") {
  return render(
    <LocaleProvider locale={locale}>
      <MemoryRouter initialEntries={["/add-ons/palaia-phone/screen"]}>
        <Routes>
          <Route path="/add-ons/:key/screen" element={<AddonScreen />} />
        </Routes>
      </MemoryRouter>
    </LocaleProvider>,
  );
}

async function socket(index: number): Promise<FakeSocket> {
  await waitFor(() => expect(FakeSocket.all.length).toBeGreaterThan(index));
  // Nothing was opened beyond it.
  expect(FakeSocket.all).toHaveLength(index + 1);
  return FakeSocket.all[index]!;
}

/** The page with a new image behind it, in `scene`. */
async function phoneIn(scene: PhoneScene, revision = 0, more?: object) {
  const view = mount();
  const control = await socket(0);
  control.open();
  control.is(scene, revision, more);
  return { control, ...view };
}

const button = (name: string) => screen.getByRole("button", { name });
const noButton = (name: string) =>
  expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();

let tickets: ReturnType<typeof vi.fn>;
let memoryUse: MockInstance<typeof api.memoryUse>;

beforeEach(() => {
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.spyOn(api, "listInstalledAddons").mockResolvedValue([phone]);
  memoryUse = vi.spyOn(api, "memoryUse").mockResolvedValue({ server: null, addons: null });
  let n = 0;
  tickets = vi
    .spyOn(api, "issueWebSocketTicket")
    .mockImplementation(async () => ({ ticket: `t-${++n}`, expires_in: 30 })) as never;
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  viewers.length = 0;
  FakeSocket.all.length = 0;
});

describe("a new Phone image", () => {
  it("gets one ticketed connection, asked for the controls, and no screen", async () => {
    mount();
    const control = await socket(0);
    expect(control.url).toMatch(/\/api\/market\/installed\/palaia-phone\/screen\?ticket=t-1$/);
    expect(control.sent).toEqual([]);
    control.open();
    expect(control.sent).toEqual(["palaia.phone/v1"]);
    // The screen's greeting can cross the request.
    control.says(GREETING);
    control.is("first", 0);

    expect(screen.getByRole("heading", { name: scenes.first[0] })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Phone (Beta)" })).toBeInTheDocument();
    expect(tickets).toHaveBeenCalledTimes(1);
    expect(viewers).toHaveLength(0);
    // No word about signing in to websites, which this step does not need.
    expect(document.body).not.toHaveTextContent(/websites|keeps the sign-in/);
  });

  it("goes from the audio check to a finished test call", async () => {
    const { control } = await phoneIn("first");
    fireEvent.click(button(en.check));
    expect(control.commands).toEqual([{ action: "check", revision: 0 }]);
    control.is("checking", 1);
    noButton(en.check);
    control.is("out", 2);
    control.is("in", 3);
    control.is("sip", 4);
    control.is("login", 5);
    expect(screen.getByText(scenes.login[1])).toHaveTextContent(/sign in/);

    fireEvent.click(button(en.openChat));
    expect(control.commands.at(-1)).toEqual({ action: "firefox", revision: 5 });
    expect(viewers).toHaveLength(0);
    control.is("voice", 6);
    const second = await socket(1);
    expect(second.url).toMatch(/\?ticket=t-2$/);
    await waitFor(() => expect(viewers).toHaveLength(1));
    expect(viewers[0]!.channel).toBe(second);
    expect(second.sent).toEqual([]);
    // What to do is said right above ChatGPT's window, in order.
    const todo = screen.getByText(en.chatSteps[0]!).closest("ol")!;
    expect(within(todo).getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      en.chatSteps,
    );
    expect(screen.getAllByText(", done")).toHaveLength(1);

    control.is("ready", 7);
    expect(screen.getAllByText(", done")).toHaveLength(2);
    expect(screen.queryByText(en.chatSteps[0]!)).not.toBeInTheDocument();
    fireEvent.click(button(en.toCall));
    expect(screen.getByRole("heading", { name: scenes.ready[0] })).toHaveFocus();
    fireEvent.click(button(en.call));
    expect(control.commands.at(-1)).toEqual({ action: "call", revision: 7 });
    control.is("starting", 8);

    const levels = [
      Array.from({ length: 100 }, (_, i) => (i === 4 ? 96 : 0)),
      Array.from({ length: 100 }, (_, i) => (i > 9 && i < 36 ? 64 : 0)),
    ];
    control.is("live", 9, { levels });
    expect(screen.getByRole("timer")).toHaveTextContent("7 s left");
    expect(screen.getByRole("progressbar")).toHaveAttribute("value", "3600");
    expect(screen.getByText("172 audio packets received, 90 of them with sound")).toBeVisible();
    const out = within(screen.getByRole("group", { name: en.toChatGpt }));
    expect(out.getByText("Test greeting, peak 76%")).toBeInTheDocument();
    expect(out.getByText("Sent")).toBeInTheDocument();
    const back = within(screen.getByRole("group", { name: en.toPhone }));
    expect(back.getByText("Answer, peak 50%")).toBeInTheDocument();
    const drawn = back.getByText("Sound").closest(".phone-route")!.querySelector(".phone-route__levels path");
    expect(drawn!.getAttribute("d")!.match(/M/g)).toHaveLength(100);

    fireEvent.click(button(en.stop));
    expect(control.commands.at(-1)).toEqual({ action: "stop", revision: 9 });
    control.is("stopping", 10);
    noButton(en.stop);
    control.is("stopped", 11);
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
    fireEvent.click(button(en.again));
    control.is("done", 14);
    expect(screen.getByText(/^498 audio packets/)).toBeInTheDocument();
    expect(button(en.testAgain)).toBeEnabled();
  });

  it("offers a way on from every state that is not busy", async () => {
    const { control } = await phoneIn("first");
    const busy: PhoneScene[] = ["checking", "out", "in", "sip", "stopping"];
    PHONE_SCENES.forEach((scene, i) => {
      control.is(scene, i + 1);
      const card = screen.getByRole("region", { name: scenes[scene][0] });
      expect(within(card).getByText(scenes[scene][1])).toBeInTheDocument();
      const main = card.querySelectorAll(".btn--primary, .btn--destructive");
      expect([scene, main.length]).toEqual([scene, busy.includes(scene) ? 0 : 1]);
      for (const b of main) expect(b).not.toHaveAttribute("aria-disabled");
    });
  });

  it("recovers from an interrupted call with the add-on's own command", async () => {
    const { control } = await phoneIn("drop", 4);
    fireEvent.click(button(en.checkLink));
    expect(control.commands).toEqual([{ action: "retry", revision: 4 }]);
  });
});

describe("ChatGPT's browser", () => {
  it("hides without touching the browser, the call or the controls", async () => {
    const { control } = await phoneIn("live", 3);
    // It already runs, but opens only when asked for.
    expect(FakeSocket.all).toHaveLength(1);
    fireEvent.click(button(en.showChat));
    await socket(1);
    await waitFor(() => expect(viewers).toHaveLength(1));

    fireEvent.click(button(en.hideChat));
    expect(viewers[0]!.disconnect).toHaveBeenCalledTimes(1);
    expect(control.readyState).toBe(1);
    expect(control.commands).toEqual([]);
    expect(button(en.stop)).toBeInTheDocument();
    expect(button(en.showChat)).toHaveFocus();

    // Shown again: another connection with another ticket.
    fireEvent.click(button(en.showChat));
    expect((await socket(2)).url).toMatch(/\?ticket=t-3$/);
  });

  it("hides in a browser whose scrollIntoView answers with a promise", async () => {
    const before = Element.prototype.scrollIntoView;
    const scroll = vi.fn(() => Promise.resolve());
    Element.prototype.scrollIntoView = scroll as unknown as typeof before;
    try {
      await phoneIn("voice", 1);
      fireEvent.click(button(en.showChat));
      expect(scroll).toHaveBeenCalled();
      fireEvent.click(button(en.hideChat));
      expect(button(en.showChat)).toBeInTheDocument();
    } finally {
      Element.prototype.scrollIntoView = before;
    }
  });

  it("goes when the browser ends, and does not come back by itself", async () => {
    const { control } = await phoneIn("voice", 1);
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    control.is("browser_failed", 2);
    expect(viewers[0]!.disconnect).toHaveBeenCalled();
    noButton(en.hideChat);
    control.is("voice", 3); // opened in another tab
    noButton(en.hideChat);
  });

  it("says when its own connection is refused, and the controls stay", async () => {
    const { control } = await phoneIn("voice", 1);
    tickets.mockRejectedValueOnce(new Error("no"));
    fireEvent.click(button(en.showChat));
    expect(await screen.findByText("The screen is not connected")).toBeInTheDocument();
    expect(viewers).toHaveLength(0);
    expect(control.readyState).toBe(1);
    fireEvent.click(button("Connect again"));
    await waitFor(() => expect(viewers).toHaveLength(1));
    expect(FakeSocket.all).toHaveLength(2);
  });

  it("does not open late when the add-on passed over the command", async () => {
    const { control } = await phoneIn("login", 5);
    vi.useFakeTimers();
    fireEvent.click(button(en.openChat));
    act(() => void vi.advanceTimersByTime(2_000));
    control.is("voice", 6);
    noButton(en.hideChat);
    expect(button(en.showChat)).toBeInTheDocument();
  });
});

describe("a window that stays empty", () => {
  const more = { actions: ["firefox"] };

  it("restarts ChatGPT on request, and shows it again", async () => {
    const { control } = await phoneIn("voice", 1, more);
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    expect(screen.getByText(en.restartHint)).toBeInTheDocument();
    fireEvent.click(button(en.restartChat));
    expect(control.commands).toEqual([{ action: "firefox", revision: 1 }]);
    // The add-on ends the old browser first and takes no command meanwhile.
    control.is("voice", 2, { actions: [] });
    expect(button(en.restarting)).toHaveAttribute("aria-disabled", "true");
    expect(button(en.hideChat)).toBeInTheDocument();
    control.is("voice", 2, more);
    expect(button(en.restartChat)).toBeEnabled();
  });

  it("offers no restart for an image that has none", async () => {
    await phoneIn("voice", 1, { actions: [] });
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    noButton(en.restartChat);
    noButton(en.restarting);
    expect(screen.queryByText(en.restartHint)).not.toBeInTheDocument();
  });

  it("says when the add-on is short of memory", async () => {
    const GB = 1024 ** 3;
    const use = { upstream_key: "palaia-phone", name: "Phone (Beta)", used: 0.95 * GB, limit: GB };
    memoryUse.mockResolvedValue({
      server: null,
      addons: [{ ...use, high: true, ran_out_at: null }],
    });
    await phoneIn("voice", 1);
    expect(memoryUse).not.toHaveBeenCalled();
    fireEvent.click(button(en.showChat));
    expect(await screen.findByText(en.memoryTitle)).toBeInTheDocument();
    expect(screen.getByText(en.memoryFull("973 MB", "1 GB"))).toBeInTheDocument();
  });

  it.each([
    [60, true],
    [3600, false],
  ])("says that it ran out %i s ago: %s", async (ago, said) => {
    const at = Date.now() / 1000 - ago;
    const use = { upstream_key: "palaia-phone", name: "Phone (Beta)", used: 1, limit: 100 };
    memoryUse.mockResolvedValue({ server: null, addons: [{ ...use, high: false, ran_out_at: at }] });
    await phoneIn("voice", 1);
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(memoryUse).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryAllByText(en.memoryRanOutTitle)).toHaveLength(said ? 1 : 0);
  });
});

describe("a step the add-on ends by itself", () => {
  it("offers to connect again when nothing follows for a minute", async () => {
    const { control } = await phoneIn("first");
    vi.useFakeTimers();
    control.is("checking", 1);
    act(() => void vi.advanceTimersByTime(59_000));
    control.is("out", 2);
    act(() => void vi.advanceTimersByTime(59_000));
    noButton("Connect again");
    act(() => void vi.advanceTimersByTime(1_000));
    expect(button("Connect again")).toBeInTheDocument();
    expect(screen.getByText(en.lost)).toBeInTheDocument();
  });

  it.each(["checking", "starting", "live", "stopping"] as const)(
    "does not wait for ever while %s is only repeated",
    async (scene) => {
      const { control } = await phoneIn("first");
      vi.useFakeTimers();
      control.is(scene, 1);
      act(() => void vi.advanceTimersByTime(30_000));
      control.is(scene, 1);
      noButton("Connect again");
      act(() => void vi.advanceTimersByTime(30_000));
      expect(button("Connect again")).toBeInTheDocument();
    },
  );

  it("waits as long as it takes where the owner has to act", async () => {
    const { control } = await phoneIn("first");
    vi.useFakeTimers();
    control.is("checking", 1);
    control.is("login", 2);
    act(() => void vi.advanceTimersByTime(600_000));
    noButton("Connect again");
    expect(button(en.openChat)).toBeInTheDocument();
  });
});

describe("commands", () => {
  it("name the state they answer, and only one goes out per state", async () => {
    const { control } = await phoneIn("first", 0);
    fireEvent.click(button(en.check));
    fireEvent.click(button(en.check));
    expect(control.commands).toEqual([{ action: "check", revision: 0 }]);
  });

  it("can be given again when the add-on ignored a stale one", async () => {
    const { control } = await phoneIn("first", 0);
    vi.useFakeTimers();
    fireEvent.click(button(en.check));
    // Another tab was faster; this view hears nothing of it at first.
    act(() => void vi.advanceTimersByTime(2_000));
    control.is("failed", 6);
    fireEvent.click(button(en.check));
    expect(control.commands).toEqual([
      { action: "check", revision: 0 },
      { action: "check", revision: 6 },
    ]);
  });

  it("are never sent when the add-on does not take them now", async () => {
    const { control } = await phoneIn("ready", 3, { actions: [] });
    const call = button(en.call);
    expect(call).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(call);
    expect(control.commands).toEqual([]);
  });
});

describe("an image without the controls", () => {
  async function expectOldScreen() {
    await waitFor(() => expect(viewers).toHaveLength(1));
    expect(FakeSocket.all).toHaveLength(2);
    expect(FakeSocket.all[0]!.readyState).toBe(3);
    expect(viewers[0]!.channel).toBe(FakeSocket.all[1]);
    expect(FakeSocket.all[1]!.sent).toEqual([]);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Phone (Beta): screen");
    expect(document.body).toHaveTextContent("This is what the add-on shows on your server.");
    expect(document.body).not.toHaveTextContent(/sign in/i);
  }

  it("shows its screen after its greeting and a closed connection", async () => {
    mount();
    const control = await socket(0);
    control.open();
    control.says(GREETING);
    control.ends(CLOSE_ENDED, "The add-on ended the screen.");
    await expectOldScreen();
  });

  it("shows its screen when the connection ends before the greeting", async () => {
    mount();
    const control = await socket(0);
    control.open();
    control.ends(CLOSE_ENDED, "The add-on ended the screen.");
    await expectOldScreen();
  });

  it("shows its screen when nothing follows the greeting", async () => {
    mount();
    const control = await socket(0);
    vi.useFakeTimers();
    control.open();
    control.says(GREETING);
    await act(() => vi.advanceTimersByTimeAsync(3_900));
    expect(viewers).toHaveLength(0);
    await act(() => vi.advanceTimersByTimeAsync(200));
    vi.useRealTimers();
    await expectOldScreen();
  });

  it("shows its screen for a version of the protocol palaia does not know", async () => {
    mount();
    const control = await socket(0);
    control.open();
    control.is("first", 0, { v: 2 });
    await expectOldScreen();
  });

  it("is asked for controls again on Connect again: it may have been updated", async () => {
    mount();
    const control = await socket(0);
    control.open();
    control.ends(CLOSE_ENDED);
    await expectOldScreen();
    FakeSocket.all[1]!.ends(4502, "Phone (Beta) is not running.");
    expect(screen.getByText("Phone (Beta) is not running.")).toBeInTheDocument();
    fireEvent.click(button("Connect again"));
    const next = await socket(2);
    next.open();
    expect(next.sent).toEqual(["palaia.phone/v1"]);
    next.is("first", 0);
    expect(button(en.check)).toBeInTheDocument();
  });
});

describe("a lost or refused connection", () => {
  it("says why the ticket was refused, and takes a new one", async () => {
    tickets.mockRejectedValueOnce(new Error("no"));
    mount();
    expect(await screen.findByText(en.closedTitle)).toBeInTheDocument();
    expect(FakeSocket.all).toHaveLength(0);
    fireEvent.click(button(en.connectAgain));
    const control = await socket(0);
    control.open();
    control.is("first", 0);
    expect(button(en.check)).toBeInTheDocument();
  });

  it.each([
    [4401, "", en.signInAgain],
    [4403, "", en.refused],
    [4502, "Phone (Beta) is not running.", "Phone (Beta) is not running."],
    [1006, "", en.lost],
  ])("explains close code %i and shows no old screen", async (code, reason, text) => {
    mount();
    (await socket(0)).ends(code, reason);
    expect(screen.getByRole("status")).toHaveTextContent(text);
    expect(screen.getByRole("status")).not.toHaveTextContent(en.keepsGoing);
    expect(viewers).toHaveLength(0);
    expect(FakeSocket.all).toHaveLength(1);
  });

  it("closes ChatGPT's view with the controls, and picks the call up again", async () => {
    const { control } = await phoneIn("live", 9);
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    control.ends(1006);
    expect(viewers[0]!.disconnect).toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(en.keepsGoing);
    noButton(en.stop);

    fireEvent.click(button(en.connectAgain));
    const next = await socket(2);
    expect(next.url).toMatch(/\?ticket=t-3$/);
    next.open();
    next.is("live", 9);
    expect(button(en.stop)).toBeInTheDocument();
    expect(viewers).toHaveLength(1); // ChatGPT opens again only when asked for
  });

  it("stops at a message that makes no sense instead of showing it", async () => {
    const { control } = await phoneIn("first");
    control.says('{"v":1,"scene":"<b>owned</b>"}');
    expect(control.readyState).toBe(3);
    expect(screen.getByRole("status")).toHaveTextContent(en.unreadable);
    expect(document.body).not.toHaveTextContent("owned");
    expect(viewers).toHaveLength(0);
  });

  it("gives up on an add-on that says nothing at all", async () => {
    mount();
    const control = await socket(0);
    // The timer started with real time: begin again under fake time.
    control.ends(1006);
    vi.useFakeTimers();
    fireEvent.click(button(en.connectAgain));
    await act(() => vi.advanceTimersByTimeAsync(0));
    FakeSocket.all[1]!.open();
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(screen.getByRole("status")).toHaveTextContent(en.lost);
    expect(FakeSocket.all[1]!.readyState).toBe(3);
  });

  it("closes both connections, and sends no command, when the page is left", async () => {
    const { control, unmount } = await phoneIn("live", 9);
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    unmount();
    expect(control.readyState).toBe(3);
    expect(viewers[0]!.disconnect).toHaveBeenCalled();
    expect(control.commands).toEqual([]);
  });
});

describe("the keyboard", () => {
  it("stays with the test when the pressed button goes", async () => {
    const { control } = await phoneIn("first");
    button(en.check).focus();
    fireEvent.click(button(en.check));
    control.is("checking", 1);
    expect(screen.getByRole("heading", { name: scenes.checking[0] })).toHaveFocus();
  });

  it("goes to ChatGPT and comes back with F6, which ChatGPT never gets", async () => {
    await phoneIn("voice", 1);
    button(en.showChat).focus();
    fireEvent.click(button(en.showChat));
    await waitFor(() => expect(viewers).toHaveLength(1));
    const { connect, target, focus } = viewers[0]!;
    const keys = vi.fn();
    const canvas = target.querySelector("canvas")!;
    canvas.addEventListener("keydown", keys);
    act(connect);
    expect(canvas).toHaveFocus();
    fireEvent.keyDown(canvas, { key: "Tab" });
    expect(keys).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(canvas, { key: "F6" });
    expect(keys).toHaveBeenCalledTimes(1);
    expect(button(en.hideChat)).toHaveFocus();

    fireEvent.click(button(en.toChat));
    expect(focus).toHaveBeenCalledTimes(2);
    expect(canvas).toHaveFocus();
  });

  it("is not taken from somewhere else on the page", async () => {
    const { control } = await phoneIn("first");
    const back = screen.getByRole("link", { name: "Done" });
    back.focus();
    control.is("checking", 1);
    expect(back).toHaveFocus();
  });
});

it.each(LOCALES)("speaks %s, and is free of serious axe findings", async (locale) => {
  mount(locale);
  const control = await socket(0);
  control.open();
  control.is("voice", 1);
  const t = phoneMessages.byLocale[locale];
  expect(
    screen.getByRole("heading", { name: phoneSceneMessages.byLocale[locale].voice[0] }),
  ).toBeInTheDocument();
  fireEvent.click(button(t.showChat));
  await waitFor(() => expect(viewers).toHaveLength(1));
  const results = await axe.run(document.body, {
    rules: { "color-contrast": { enabled: false }, region: { enabled: false } },
  });
  const serious = results.violations.filter((v) =>
    ["serious", "critical"].includes(v.impact ?? ""),
  );
  expect(serious.map((v) => [v.id, v.nodes.map((n) => n.html)])).toEqual([]);
});
