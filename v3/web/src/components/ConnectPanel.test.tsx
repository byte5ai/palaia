/**
 * ConnectPanel — connecting one AI app.
 *
 * Issue 703: one step at a time, one status line tied to the key (or the
 * sign-in) on screen, everything else under "More options"; browser
 * sign-in first where the app and this palaia can, the access key as the
 * fallback. Issue 270: per-memory Read/Save, all checked; untouched sends
 * no `scopes` (the server default), unchecking sends a narrower list,
 * unchecking all is blocked. Issue 318: the snippets carry the freshly
 * created access key. Report §3.4/§5.5: only existing tool sets can be
 * chosen, and access can be revoked or the key replaced.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GatewayProfile, SignedInApp, TokenInfo } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import type { GuidedClient } from "../lib/clients";
import { TOKEN_PLACEHOLDER } from "../lib/clients";
import { ConnectPanel } from "./ConnectPanel";
import { ToastProvider } from "./Toast";

function DummyIcon() {
  return null;
}

const CLIENT: GuidedClient = {
  kind: "guided",
  id: "test-client",
  name: "Test Client",
  icon: DummyIcon,
  estimate: "one command · 1 min",
  when: "For testing the connect panel.",
  command: (origin, profile, token) =>
    `connect ${origin}/mcp/${profile} --token ${token ?? TOKEN_PLACEHOLDER}`,
  prompt: (origin, profile, token) =>
    `Please connect to ${origin}/mcp/${profile} with ${token ?? TOKEN_PLACEHOLDER}`,
  configFile: (origin, profile, token) => ({
    filename: "test.json",
    mimeType: "application/json",
    content: `{"url": "${origin}/mcp/${profile}", "token": "${token ?? TOKEN_PLACEHOLDER}"}`,
  }),
};

const SIGN_IN_ID = "https://client.example/metadata.json";
const ISSUER = "https://hub.example.com";

/** The same app, able to sign in with the owner's account. */
const SIGNING_CLIENT: GuidedClient = {
  ...CLIENT,
  signIn: {
    clientId: SIGN_IN_ID,
    command: (mcpUrl) => `add ${mcpUrl}\nlogin`,
    prompt: (mcpUrl) => `Please add ${mcpUrl}`,
  },
};

const KEY: TokenInfo = {
  id: "tok_1",
  name: "Test Client",
  profile: "default",
  scopes: ["vault:work:read", "vault:work:write"],
  created_at: "2026-01-01T00:00:00Z",
  revoked_at: null,
  last_used_at: null,
};

const ISSUED = { info: KEY, token: "plt_secret" };

const DEFAULT_PROFILE: GatewayProfile = {
  path: "default",
  label: null,
  vaults: ["work", "personal"],
  stash: false,
  telegram: false,
  hidden_tools: [],
  semantic_routing: false,
  tool_count: 15,
  upstreams: [],
  managed: false,
};

const CODEX_ONLY: GatewayProfile = { ...DEFAULT_PROFILE, path: "codex-only", vaults: ["work"], tool_count: 4 };

function signedIn(overrides: Partial<SignedInApp> = {}): SignedInApp {
  return {
    client_id: SIGN_IN_ID,
    client_name: "Test Client",
    profile: "default",
    signed_in_at: new Date(Date.now() - 60_000).toISOString(),
    ...overrides,
  };
}

function mount(props: Partial<Parameters<typeof ConnectPanel>[0]> = {}) {
  return render(
    <ToastProvider>
      <ConnectPanel client={CLIENT} {...props} />
    </ToastProvider>,
  );
}

/** The memory permission boxes (Read …, Save to …), not the manage-palaia one. */
const PERMISSION = { name: /^(Read|Save to) / };

/** The "More options" disclosure of the panel. */
function more(): HTMLDetailsElement {
  return screen.getByText("More options", { selector: "summary" }).closest("details")!;
}

function openMore(): HTMLDetailsElement {
  const details = more();
  fireEvent.click(within(details).getByText("More options"));
  details.open = true;
  return details;
}

/** Everything outside "More options" — what the panel shows at a glance. */
function atAGlance(): string {
  const card = more().closest(".card")!.cloneNode(true) as HTMLElement;
  card.querySelectorAll("details").forEach((details) => details.remove());
  return card.textContent ?? "";
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("one step at a time (issue 703)", () => {
  it("starts with creating the key; what the app may use waits under More options", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE, CODEX_ONLY]);

    mount();

    expect(await screen.findByText("Create an access key for Test Client")).toBeInTheDocument();
    await screen.findByText("personal");
    expect(screen.getByRole("button", { name: "Create access key" })).toBeInTheDocument();
    // The permissions, the tool set: there, but folded away.
    expect(more().open).toBe(false);
    expect(within(more()).getAllByRole("checkbox", PERMISSION)).toHaveLength(4);
    expect(within(more()).getByLabelText("Tool set")).toBeInTheDocument();
    // Nothing of a later step yet, and no second status line.
    const shown = atAGlance();
    expect(shown).not.toMatch(/connect https?:/);
    expect(shown).not.toMatch(/Replace access key|Revoke access|Waiting for|Connected/);
  });

  it("then shows only the command to paste, and waits for this app", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Create access key" }));

    await screen.findByText(/^connect .*\/mcp\/default --token plt_secret$/);
    const shown = atAGlance();
    expect(shown).not.toContain("Create an access key");
    expect(shown.match(/Waiting for Test Client …/g)).toHaveLength(1);
    expect(shown).not.toMatch(/Connected/);
    // The prompt, the file, the key alone, Replace and Revoke: under More options.
    expect(shown).not.toMatch(/Please connect to|Download test\.json|shown once|Replace access key|Revoke access/);
    const options = openMore();
    expect(within(options).getByText(/with plt_secret$/)).toBeInTheDocument();
    expect(within(options).getByText("Download test.json")).toBeInTheDocument();
    expect(within(options).getByText("plt_secret")).toBeInTheDocument();
    expect(within(options).getByRole("button", { name: "Replace access key" })).toBeInTheDocument();
    expect(within(options).getByRole("button", { name: "Revoke access" })).toBeInTheDocument();
  });

  it("once connected, says since when and brings Replace and Revoke forward", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([
      { ...KEY, last_used_at: new Date(Date.now() - 120_000).toISOString() },
    ]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));

    mount();

    expect(await screen.findByText("Last request 2 min ago")).toBeInTheDocument();
    expect(screen.getByText("Connected", { selector: ".pill" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace access key" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revoke access" })).toBeInTheDocument();
    expect(screen.queryByText(/Waiting for/)).not.toBeInTheDocument();
    expect(screen.queryByText(/--token/)).not.toBeInTheDocument();
  });

  it("a key it can't show again: try the app first, replace it if it was never set up", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([KEY]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));

    mount();

    expect(await screen.findByText("Already set up Test Client? Then try it")).toBeInTheDocument();
    expect(screen.getByText(/Ask Test Client: “What do you remember about this project\?”/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace access key" })).toBeInTheDocument();
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
    // No command that cannot work: no placeholder, no key.
    expect(screen.queryByText(new RegExp(TOKEN_PLACEHOLDER))).not.toBeInTheDocument();
    expect(screen.queryByText("plt_secret")).not.toBeInTheDocument();
  });
});

describe("choosing what the app can use (issue 270)", () => {
  it("lists every memory of the tool set, Read and Save both checked", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);

    mount();

    expect(await screen.findByText("Choose what Test Client can use")).toBeInTheDocument();
    expect(await screen.findByText("work")).toBeInTheDocument();
    expect(screen.getByText("personal")).toBeInTheDocument();
    const boxes = screen.getAllByRole("checkbox", PERMISSION) as HTMLInputElement[];
    expect(boxes).toHaveLength(4);
    expect(boxes.every((box) => box.checked)).toBe(true);
    expect(screen.getByLabelText("Save to work")).toBeChecked();
  });

  it("sends the narrower list once a box is unchecked", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount();
    await screen.findByText("work");
    openMore();
    fireEvent.click(screen.getByLabelText("Save to work"));
    fireEvent.click(screen.getByRole("button", { name: /create access key/i }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      name: "Test Client",
      profile: "default",
      scopes: ["vault:work:read", "vault:personal:read", "vault:personal:write"],
    });
  });

  it("sends no scopes at all when nobody touches the boxes", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount();
    await screen.findByText("work");
    fireEvent.click(screen.getByRole("button", { name: /create access key/i }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({ name: "Test Client", profile: "default" });
  });

  it("blocks creating a key that would grant nothing", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([{ ...DEFAULT_PROFILE, vaults: ["work"] }]);

    mount();
    await screen.findByText("work");
    openMore();
    fireEvent.click(screen.getByLabelText("Read work"));
    fireEvent.click(screen.getByLabelText("Save to work"));

    expect(screen.getByRole("alert")).toHaveTextContent("Select at least one memory.");
    expect(screen.getByRole("button", { name: /create access key/i })).toBeDisabled();
  });

  it("still creates a key, without a picker, when no tool sets are known", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /create access key/i }));

    expect(screen.queryAllByRole("checkbox", PERMISSION)).toHaveLength(0);
    await waitFor(() => expect(create).toHaveBeenCalledWith({ name: "Test Client", profile: "default" }));
  });
});

describe("the tool set (report §3.4)", () => {
  it("offers only existing tool sets and creates the key for the one picked", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE, CODEX_ONLY]);
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount();
    await screen.findByText("personal");
    // No free-text name anywhere.
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    const select = screen.getByLabelText("Tool set") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["default", "codex-only"]);
    fireEvent.change(select, { target: { value: "codex-only" } });
    expect(screen.queryByText("personal")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /create access key/i }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({ name: "Test Client", profile: "codex-only" }),
    );
  });

  it("never suggests a tool set that does not exist", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([CODEX_ONLY]);
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount({ defaultProfile: "default" });
    await screen.findByText("work");
    fireEvent.click(screen.getByRole("button", { name: /create access key/i }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({ name: "Test Client", profile: "codex-only" }),
    );
  });
});

describe("the access key in the snippets (issue 318)", () => {
  it("fills the new key into the command, prompt and config file, and shows it once", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);
    const blobs: Blob[] = [];
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: (blob: Blob) => {
          blobs.push(blob);
          return "blob:test";
        },
        revokeObjectURL: () => {},
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /create access key/i }));

    const command = await screen.findByText(/^connect .*\/mcp\/default --token plt_secret$/);
    expect(command.textContent).not.toContain(TOKEN_PLACEHOLDER);
    const options = openMore();
    expect(within(options).getByText("Access key (shown once)")).toBeInTheDocument();
    expect(within(options).getByText(/palaia can.t show it again/i)).toBeInTheDocument();
    expect(within(options).getByText(/with plt_secret$/)).toBeInTheDocument();
    expect(await blobs.at(-1)!.text()).toContain('"token": "plt_secret"');
  });
});

describe("a downloaded settings file (issue 1059)", () => {
  function stubFile() {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );
  }

  it("warns that it replaces the app's whole file", async () => {
    stubFile();
    const client: GuidedClient = {
      ...CLIENT,
      configFile: (origin, profile, token) => ({
        ...CLIENT.configFile!(origin, profile, token),
        target: "~/.gemini/settings.json",
      }),
    };
    mount({ client });
    fireEvent.click(await screen.findByRole("button", { name: /create access key/i }));
    await screen.findByText(/^connect /);
    const options = openMore();
    expect(within(options).getByRole("link", { name: "Download test.json" })).toBeInTheDocument();
    expect(
      within(options).getByText(
        "This is a complete ~/.gemini/settings.json with only palaia in it. Use it only if " +
          "that file holds nothing else yet: saved there, it replaces everything in it. " +
          "Otherwise add the entry above to the file you have.",
      ),
    ).toBeInTheDocument();
    expect(within(options).queryByText(/Save it where/)).toBeNull();
  });

  it("only says where to save a file that is not a whole copy", async () => {
    stubFile();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /create access key/i }));
    await screen.findByText(/^connect /);
    const options = openMore();
    expect(within(options).getByText("Save it where Test Client reads its settings.")).toBeInTheDocument();
    expect(within(options).queryByText(/replaces everything/)).toBeNull();
  });
});

describe("revoking and replacing (report §5.5)", () => {
  it("revokes every live key of the app after a confirmation, and starts over", async () => {
    const other = { ...KEY, id: "tok_2" };
    vi.spyOn(api, "listTokens").mockResolvedValue([KEY, other, { ...KEY, id: "x", name: "Another app" }]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    const revoke = vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);
    const onTokenRevoked = vi.fn();

    mount({ onTokenRevoked });
    await screen.findByText("Already set up Test Client? Then try it");
    fireEvent.click(within(openMore()).getByRole("button", { name: "Revoke access" }));
    const dialog = screen.getByRole("dialog", { name: "Revoke access for Test Client?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Revoke access" }));

    await waitFor(() => expect(onTokenRevoked).toHaveBeenCalled());
    expect(revoke.mock.calls.map((call) => call[0]).sort()).toEqual(["tok_1", "tok_2"]);
    expect(await screen.findByRole("button", { name: /create access key/i })).toBeInTheDocument();
  });

  it("replaces the key: a new one with the same permissions, then the old one revoked", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([KEY]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    const create = vi
      .spyOn(api, "createToken")
      .mockResolvedValue({ info: { ...KEY, id: "tok_new" }, token: "plt_new" });
    const revoke = vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Replace access key" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Replace access key" }));

    await waitFor(() => expect(revoke).toHaveBeenCalledWith("tok_1"));
    expect(create).toHaveBeenCalledWith({
      name: "Test Client",
      profile: "default",
      scopes: ["vault:work:read", "vault:work:write"],
    });
    expect(revoke).not.toHaveBeenCalledWith("tok_new");
    expect(await screen.findByText(/--token plt_new$/)).toBeInTheDocument();
  });

  it("after a replacement, waits for the new key — the old key's requests don't count", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const used = new Date(Date.now() - 120_000).toISOString();
    const oldKey = { ...KEY, last_used_at: used };
    const newKey = { ...KEY, id: "tok_new", created_at: new Date().toISOString() };
    const list = vi.spyOn(api, "listTokens").mockResolvedValue([oldKey]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.spyOn(api, "createToken").mockResolvedValue({ info: newKey, token: "plt_new" });
    vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);

    mount();
    expect(await screen.findByText("Last request 2 min ago")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Replace access key" }));
    // From here on palaia lists the old key — revoked, but with its last
    // request — and the new one, not used yet.
    list.mockResolvedValue([{ ...oldKey, revoked_at: new Date().toISOString() }, newKey]);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace access key" }));

    expect(await screen.findByText(/--token plt_new$/)).toBeInTheDocument();
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
    expect(screen.queryByText("Connected", { selector: ".pill" })).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
    expect(screen.queryByText("Connected", { selector: ".pill" })).not.toBeInTheDocument();

    // The new key's first request.
    list.mockResolvedValue([
      { ...oldKey, revoked_at: new Date().toISOString() },
      { ...newKey, last_used_at: new Date().toISOString() },
    ]);
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(await screen.findByText("Connected", { selector: ".pill" })).toBeInTheDocument();
    expect(screen.queryByText(/Waiting for/)).not.toBeInTheDocument();
  });

  it("keeps the new key on screen when palaia then can't list the old ones", async () => {
    vi.spyOn(api, "listTokens")
      .mockResolvedValueOnce([KEY])
      .mockRejectedValue(new Error("connection dropped"));
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.spyOn(api, "createToken").mockResolvedValue({ info: { ...KEY, id: "tok_new" }, token: "plt_new" });
    vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Replace access key" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace access key" }));

    expect(await screen.findByText(/--token plt_new$/)).toBeInTheDocument();
    expect(within(more()).getByText("plt_new")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/the old one may still work/i);
  });

  it("reports the old keys it did turn off when a later one fails", async () => {
    const second = { ...KEY, id: "tok_2" };
    vi.spyOn(api, "listTokens").mockResolvedValue([KEY, second]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.spyOn(api, "createToken").mockResolvedValue({ info: { ...KEY, id: "tok_new" }, token: "plt_new" });
    vi.spyOn(api, "revokeToken").mockImplementation(async (id: string) => {
      if (id === "tok_2") throw new Error("connection dropped");
    });
    const onTokenRevoked = vi.fn();

    mount({ onTokenRevoked });
    fireEvent.click(await screen.findByRole("button", { name: "Replace access key" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace access key" }));

    expect(await screen.findByText(/--token plt_new$/)).toBeInTheDocument();
    await waitFor(() => expect(onTokenRevoked).toHaveBeenCalledWith(["tok_1"]));
    expect(screen.getByRole("alert")).toHaveTextContent(/the old one may still work/i);
  });
});

describe("signing in with the palaia account (issue 703)", () => {
  it("is the way offered first: the paste carries the address, no key", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listSignIns").mockResolvedValue([]);
    const create = vi.spyOn(api, "createToken");

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });

    const command = await screen.findByText(/^add /);
    expect(command.textContent).toBe(`add ${ISSUER}/mcp/default/\nlogin`);
    expect(screen.getByText("Paste this into a terminal and press Enter")).toBeInTheDocument();
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
    expect(atAGlance()).not.toMatch(/Create access key|access key for/);
    expect(within(more()).getByText(`Please add ${ISSUER}/mcp/default/`)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it("turns to Connected once this app signed in for this tool set", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    // Another app, and this app for another tool set: neither is this connection.
    const look = vi
      .spyOn(api, "listSignIns")
      .mockResolvedValue([
        signedIn({ client_id: "https://other.example/app.json" }),
        signedIn({ profile: "codex-only" }),
      ]);
    const onSignedIn = vi.fn();

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER, onSignedIn });
    expect(await screen.findByText("Waiting for Test Client …")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(look.mock.calls.length).toBeGreaterThan(1);
    expect(screen.queryByText("Connected", { selector: ".pill" })).not.toBeInTheDocument();

    const mine = signedIn();
    look.mockResolvedValue([mine]);
    await act(() => vi.advanceTimersByTimeAsync(10_000));

    expect(await screen.findByText("Connected", { selector: ".pill" })).toBeInTheDocument();
    expect(screen.getByText("Signed in 1 min ago")).toBeInTheDocument();
    expect(screen.queryByText(/Waiting for/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^add /)).not.toBeInTheDocument();
    expect(onSignedIn).toHaveBeenCalledWith(mine);
    // Connected: no more asking.
    const asked = look.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(120_000));
    expect(look.mock.calls.length).toBe(asked);
  });

  it("stops asking on a palaia without a sign-in server", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const look = vi
      .spyOn(api, "listSignIns")
      .mockRejectedValue(new ApiError("/api/auth/sign-ins", 404, {}));

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });
    await screen.findByText("Waiting for Test Client …");
    await act(() => vi.advanceTimersByTimeAsync(120_000));
    expect(look).toHaveBeenCalledTimes(1);
  });

  it("keeps the access key as the way without sign-in, or when the person picks it", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listSignIns").mockResolvedValue([]);

    const first = mount({ client: SIGNING_CLIENT, signInIssuer: null });
    expect(await screen.findByRole("button", { name: "Create access key" })).toBeInTheDocument();
    expect(screen.queryByText(/^add /)).not.toBeInTheDocument();
    first.unmount();

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });
    await screen.findByText(/^add /);
    fireEvent.click(within(openMore()).getByRole("button", { name: "Use an access key instead" }));
    expect(await screen.findByRole("button", { name: "Create access key" })).toBeInTheDocument();
    fireEvent.click(within(openMore()).getByRole("button", { name: "Sign in with your account instead" }));
    expect(await screen.findByText(/^add /)).toBeInTheDocument();
  });

  it("offers Connect again for a sign-in it finds, and then waits for a newer one", async () => {
    // palaia cannot see Claude Code drop its sign-in (removing palaia there
    // tells it nothing), so an earlier sign-in must not stand in for the
    // one on another computer, or a second paste on this one.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const earlier = signedIn({ signed_in_at: new Date(Date.now() - 5 * 86_400_000).toISOString() });
    const look = vi.spyOn(api, "listSignIns").mockResolvedValue([earlier]);

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });
    expect(await screen.findByText("Signed in 5 d ago")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Connect again" }));

    const command = await screen.findByText(/^add /);
    expect(command.textContent).toBe(`add ${ISSUER}/mcp/default/\nlogin`);
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(look.mock.calls.length).toBeGreaterThan(1);
    expect(screen.queryByText("Connected", { selector: ".pill" })).not.toBeInTheDocument();

    look.mockResolvedValue([signedIn({ signed_in_at: new Date().toISOString() }), earlier]);
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(await screen.findByText("Connected", { selector: ".pill" })).toBeInTheDocument();
    expect(screen.queryByText(/^add /)).not.toBeInTheDocument();
  });

  it("signs the app out of this tool set and goes back to the paste", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const look = vi.spyOn(api, "listSignIns").mockResolvedValue([signedIn()]);
    const revoke = vi.spyOn(api, "revokeSignIn").mockImplementation(async () => {
      look.mockResolvedValue([]);
      return { revoked: 1 };
    });
    const onSignedOut = vi.fn();

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER, onSignedOut });
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Sign Test Client out?");
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign out" }));

    expect(await screen.findByText("Test Client is signed out.")).toBeInTheDocument();
    expect(revoke).toHaveBeenCalledWith(SIGN_IN_ID, "default");
    expect(onSignedOut).toHaveBeenCalledWith(SIGN_IN_ID, "default");
    expect(await screen.findByText(/^add /)).toBeInTheDocument();
    expect(screen.getByText("Waiting for Test Client …")).toBeInTheDocument();
  });

  it("does not stay with a key the app never used: the sign-in needs none", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([KEY]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listSignIns").mockResolvedValue([]);

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });

    expect(await screen.findByText(/^add /)).toBeInTheDocument();
    expect(atAGlance()).not.toMatch(/Replace access key/);
    fireEvent.click(within(openMore()).getByRole("button", { name: "Use an access key instead" }));
    expect(await screen.findByText("Already set up Test Client? Then try it")).toBeInTheDocument();
  });

  it("shows a replaced key at once, though the app is signed in too", async () => {
    const used = { ...KEY, last_used_at: new Date(Date.now() - 120_000).toISOString() };
    vi.spyOn(api, "listTokens").mockResolvedValue([used]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listSignIns").mockResolvedValue([]);
    vi.spyOn(api, "createToken").mockResolvedValue({
      info: { ...KEY, id: "tok_new", last_used_at: null },
      token: "plt_new",
    });
    vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });
    fireEvent.click(await screen.findByRole("button", { name: "Replace access key" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace access key" }));

    expect(await screen.findByText(/--token plt_new$/)).toBeInTheDocument();
    expect(screen.queryByText(/^add /)).not.toBeInTheDocument();
  });

  it("stays with a key the app already has", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([
      { ...KEY, last_used_at: new Date(Date.now() - 120_000).toISOString() },
    ]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listSignIns").mockResolvedValue([]);

    mount({ client: SIGNING_CLIENT, signInIssuer: ISSUER });

    expect(await screen.findByText("Last request 2 min ago")).toBeInTheDocument();
    expect(screen.queryByText(/^add /)).not.toBeInTheDocument();
  });
});

/** Issue 703: "Couldn't copy" on the dashboard at http://<hub>/ — plain HTTP
 * on the tailnet, so no secure context and no `navigator.clipboard`. */
describe("copying on the plain-HTTP dashboard", () => {
  afterEach(() => {
    delete (window as { isSecureContext?: boolean }).isSecureContext;
    delete (document as { execCommand?: unknown }).execCommand;
    window.getSelection()?.removeAllRanges();
  });

  async function keyCreated() {
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    expect(navigator.clipboard).toBeUndefined();
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockRejectedValue(new Error("no gateway"));
    vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /create access key/i }));
    return screen.findByText(/^connect .*\/mcp\/default --token plt_secret$/);
  }

  it("copies the command and the key", async () => {
    const copied: string[] = [];
    Object.defineProperty(document, "execCommand", {
      value: vi.fn(() => {
        const area = document.activeElement as HTMLTextAreaElement;
        copied.push(area.value.slice(area.selectionStart, area.selectionEnd));
        return true;
      }),
      configurable: true,
    });
    const command = await keyCreated();

    fireEvent.click(within(command.closest(".snippet")!).getByRole("button", { name: /copy/i }));
    expect(await screen.findByText("Command copied.")).toBeInTheDocument();
    fireEvent.click(
      within(within(openMore()).getByText("plt_secret").closest(".keyline")!).getByRole("button", {
        name: /copy/i,
      }),
    );
    expect(await screen.findByText("Access key copied.")).toBeInTheDocument();
    expect(copied).toEqual([command.textContent, "plt_secret"]);
  });

  it("where the browser cannot copy at all, selects the command for Ctrl+C", async () => {
    Object.defineProperty(document, "execCommand", { value: () => false, configurable: true });
    const command = await keyCreated();

    fireEvent.click(within(command.closest(".snippet")!).getByRole("button", { name: /copy/i }));
    expect(await screen.findByText(/the text is selected/i)).toBeInTheDocument();
    expect(window.getSelection()?.toString()).toBe(command.textContent);
  });
});

describe("managing palaia (SPEC-703)", () => {
  it("offers the permission unticked and sends it only once ticked", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const create = vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);

    mount();
    await screen.findByText("work");
    openMore();
    const box = screen.getByRole("checkbox", { name: /let test client manage palaia/i });
    expect(box).not.toBeChecked();
    fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: /create access key/i }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      name: "Test Client",
      profile: "default",
      manage_palaia: true,
    });
  });
});

describe("an app with a desktop app and a command line (issue 1053)", () => {
  it("says under the command line's snippet what has to stay in place", async () => {
    vi.spyOn(api, "listTokens").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "createToken").mockResolvedValue(ISSUED);
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );
    const hint = "Add the export line to your shell's startup file too.";
    const client: GuidedClient = {
      ...CLIENT,
      desktopSetup: { label: "Test desktop", clientId: "desktop", steps: ["Open the settings file."] },
      terminalHint: hint,
    };

    mount({ client });
    fireEvent.click(await screen.findByRole("button", { name: "Create access key" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Codex CLI" }));

    await screen.findByText(/^connect .*\/mcp\/default --token plt_secret$/);
    expect(screen.getByText(hint)).toBeInTheDocument();
  });
});
