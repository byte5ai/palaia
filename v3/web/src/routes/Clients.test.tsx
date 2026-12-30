import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  GatewayProfile,
  ModeStatus,
  SetupStatus,
  SignedInApp,
  TokenInfo,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { CHATGPT_DESKTOP_LABEL, CLAUDE_CODE_CLIENT_ID, CLIENTS } from "../lib/clients";
import { Clients } from "./Clients";

const DEFAULT_PROFILE: GatewayProfile = {
  path: "default",
  label: null,
  vaults: ["work"],
  stash: false,
  telegram: false,
  hidden_tools: [],
  semantic_routing: false,
  tool_count: 15,
  upstreams: [],
  managed: false,
};

const CODEX_ONLY_PROFILE: GatewayProfile = { ...DEFAULT_PROFILE, path: "codex-only", tool_count: 4 };

function key(name: string, overrides: Partial<TokenInfo> = {}): TokenInfo {
  return {
    id: `t-${name}`,
    name,
    profile: "default",
    scopes: [],
    created_at: "2026-10-01T00:00:00Z",
    revoked_at: null,
    last_used_at: null,
    ...overrides,
  };
}

function stub({
  mode = "locked",
  issuer = null,
  tokens = [],
  profiles = [DEFAULT_PROFILE],
  signIns = null,
  signInActive = issuer !== null,
}: {
  mode?: "locked" | "cloud" | "open";
  issuer?: string | null;
  tokens?: TokenInfo[] | Error;
  profiles?: GatewayProfile[];
  /** `null`: a palaia without a sign-in server (the route answers 404). */
  signIns?: SignedInApp[] | null;
  /** Whether palaia's sign-in runs; `null`: the setup status is unknown. */
  signInActive?: boolean | null;
} = {}) {
  if (signInActive === null) vi.spyOn(api, "setupStatus").mockRejectedValue(new Error("offline"));
  else
    vi.spyOn(api, "setupStatus").mockResolvedValue({
      sign_in_active: signInActive,
      owner_configured: signInActive,
      issuer,
    } as SetupStatus);
  if (signIns === null) {
    vi.spyOn(api, "listSignIns").mockRejectedValue(new ApiError("/api/auth/sign-ins", 404, {}));
  } else {
    vi.spyOn(api, "listSignIns").mockResolvedValue(signIns);
  }
  vi.spyOn(api, "mode").mockResolvedValue({
    active_mode: mode,
    configured_mode: mode,
    restart_required: false,
    oauth_enabled: issuer !== null,
    oauth_issuer: issuer,
  } as unknown as ModeStatus);
  if (tokens instanceof Error) vi.spyOn(api, "listTokens").mockRejectedValue(tokens);
  else vi.spyOn(api, "listTokens").mockResolvedValue(tokens);
  vi.spyOn(api, "listGatewayProfiles").mockResolvedValue(profiles);
  vi.spyOn(api, "tokenUsage").mockRejectedValue(new ApiError("/api/auth/tokens/usage", 404, {}));
}

function mount(at = "/apps") {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <ToastProvider>
        <Clients />
      </ToastProvider>
    </MemoryRouter>,
  );
}

/** The table row of one app. */
function row(name: string): HTMLElement {
  return screen.getByRole("rowheader", { name }).closest("tr")!;
}

/** Opens an app's side panel through its row's button. */
async function openApp(name: string): Promise<HTMLElement> {
  await screen.findByRole("rowheader", { name });
  fireEvent.click(within(row(name)).getByRole("button"));
  return screen.findByRole("dialog", { name });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AI apps › Apps (report §3.5)", () => {
  it("lists every supported app with its status and says how many are connected", async () => {
    stub({
      tokens: [
        key("Claude Code CLI", { last_used_at: new Date(Date.now() - 120_000).toISOString() }),
        key("Codex"),
      ],
    });
    mount();

    expect(await screen.findByText(`1 of ${CLIENTS.length} connected`)).toBeInTheDocument();
    for (const client of CLIENTS) {
      const name = client.kind === "guided" ? client.desktopSetup?.label ?? client.name : client.name;
      expect(screen.getByRole("rowheader", { name })).toBeInTheDocument();
    }
    expect(row("Claude Code CLI")).toHaveTextContent("Connected");
    expect(row("Claude Code CLI")).toHaveTextContent("2 min ago");
    expect(row(CHATGPT_DESKTOP_LABEL)).toHaveTextContent("Waiting for first use");
    // An app nobody touched says so in plain text: no pill repeated per row.
    expect(row("LM Studio")).toHaveTextContent("Not connected");
    expect(row("LM Studio").querySelector(".pill")).toBeNull();
  });

  it("lists the apps in use first, and each row's button says what it opens", async () => {
    stub({ tokens: [key("Codex")] });
    mount();

    await screen.findByRole("rowheader", { name: CHATGPT_DESKTOP_LABEL });
    const headers = screen.getAllByRole("rowheader");
    expect(headers[0]).toHaveTextContent("In use · 1");
    expect(headers[1]).toHaveAccessibleName(CHATGPT_DESKTOP_LABEL);
    expect(headers[2]).toHaveTextContent(`Available · ${CLIENTS.length - 1}`);
    expect(within(row(CHATGPT_DESKTOP_LABEL)).getByRole("button", { name: "Manage: Codex" })).toBeInTheDocument();
    expect(within(row("LM Studio")).getByRole("button", { name: "Connect: LM Studio" })).toBeInTheDocument();
    expect(within(row("ChatGPT")).getByRole("button", { name: "How to connect: ChatGPT" })).toBeInTheDocument();
    // Nothing is open until a row is chosen.
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("says a cloud app needs Cloud mode in Private mode, with the way to set it up", async () => {
    stub({ mode: "locked" });
    mount();

    await openApp("ChatGPT");

    expect(row("ChatGPT")).toHaveTextContent("Needs Cloud mode");
    expect(screen.getByText("ChatGPT needs Cloud mode")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Set up Cloud mode" })).toHaveAttribute("href", "/settings/access");
    // The plan limit from the catalog is still said.
    expect(screen.getByText(/saving notes needs a chatgpt business, enterprise or edu workspace/i)).toBeInTheDocument();
  });

  it("opens the direct desktop setup from ChatGPT without Cloud mode", async () => {
    stub({ tokens: [key("Codex", { scopes: ["vault:work:read"] })] });
    mount();
    await openApp("ChatGPT");
    fireEvent.click(screen.getByRole("link", { name: CHATGPT_DESKTOP_LABEL }));
    expect(await screen.findByRole("heading", { name: `Connect ${CHATGPT_DESKTOP_LABEL}` })).toBeInTheDocument();
    // Its read-only key exists already: the next thing is the test prompt that only reads.
    expect(await screen.findByText(/^Search my palaia memory/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Set up Cloud mode" })).not.toBeInTheDocument();
  });

  it("sets up the desktop app's settings once its key is created", async () => {
    stub();
    vi.spyOn(api, "createToken").mockResolvedValue({ info: key("Codex"), token: "plt_desk" });
    mount("/apps?app=codex");
    fireEvent.click(await screen.findByRole("button", { name: "Create access key" }));
    expect(await screen.findByRole("tab", { name: "Desktop settings", selected: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open ChatGPT settings" })).toHaveAttribute("href", "codex://settings");
    expect(screen.getByText(`${window.location.origin}/mcp/default`)).toBeInTheDocument();
    expect(screen.getByText(/Headers.*Add header.*Authorization/)).toBeInTheDocument();
    expect(screen.getByText("Bearer plt_desk")).toBeInTheDocument();
    expect(screen.getByText(/^Save a test note/)).not.toHaveTextContent("plt_desk");
    expect(screen.queryByText(/http_headers/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Settings file" }));
    expect(screen.getByText(/http_headers = \{ Authorization = "Bearer plt_desk" \}/)).toBeInTheDocument();
    expect(screen.getByText("Waiting for Codex …")).toBeInTheDocument();
  });

  it("keeps a private desktop key and its status on the correct tool set", async () => {
    stub({
      profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE],
      tokens: [key("Codex", { last_used_at: new Date().toISOString() })],
    });
    mount("/apps?app=codex");
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("Connected")).toBeInTheDocument();
    fireEvent.change(within(panel).getByLabelText("Tool set"), { target: { value: "codex-only" } });
    expect(await within(panel).findByRole("button", { name: "Create access key" })).toBeInTheDocument();
    expect(within(panel).queryByText("Connected")).not.toBeInTheDocument();
  });

  it("waits for a Codex request on the chosen tool set, even after consent", async () => {
    const signIn = {
      client_id: "https://chatgpt.com/oauth/codex/client.json",
      client_name: "Codex",
      signed_in_at: new Date().toISOString(),
      profile: "default",
    };
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE],
      signIns: [
        { ...signIn, last_used_at: new Date(Date.now() - 60000).toISOString() },
        { ...signIn, profile: "codex-only", last_used_at: signIn.signed_in_at },
        { ...signIn, client_id: "https://chatgpt.com/oauth/client.json", last_used_at: signIn.signed_in_at },
      ],
    });
    mount("/apps?app=codex");
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("https://palaia.example.com/mcp/default")).toBeInTheDocument();
    expect(await within(panel).findByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(within(panel).queryByText("Connected")).not.toBeInTheDocument();
    expect(within(panel).getByText(/choose Authenticate and allow access/)).toBeInTheDocument();
    fireEvent.change(within(panel).getByLabelText("Tool set"), { target: { value: "codex-only" } });
    expect(await within(panel).findByText("Connected")).toBeInTheDocument();
    expect(within(panel).queryByText(/choose Authenticate and allow access/)).not.toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Connect again" }));
    expect(await within(panel).findByText("https://palaia.example.com/mcp/codex-only")).toBeInTheDocument();
    expect(within(panel).queryByText("Connected")).not.toBeInTheDocument();
  });

  it("offers a private key if browser sign-in fails", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com", signIns: [] });
    mount("/apps?app=codex");
    fireEvent.click(await screen.findByText("More options", { selector: "summary" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use an access key instead" }));
    expect(screen.getByRole("button", { name: "Create access key" })).toBeInTheDocument();
  });

  it("signs ChatGPT desktop out of the chosen tool set, with no key shown on the sign-in way", async () => {
    const signIn = {
      client_id: "https://chatgpt.com/oauth/codex/client.json",
      client_name: "Codex",
      signed_in_at: new Date(Date.now() - 60_000).toISOString(),
      last_used_at: new Date().toISOString(),
      profile: "default",
    } as SignedInApp;
    stub({ mode: "cloud", issuer: "https://palaia.example.com", signIns: [signIn] });
    const revoke = vi.spyOn(api, "revokeSignIn").mockResolvedValue(undefined as never);
    mount("/apps?app=codex");
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("Connected")).toBeInTheDocument();
    expect(within(panel).queryByText(/Bearer/)).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Create access key" })).not.toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText(/choose Authenticate next to palaia in ChatGPT/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Sign out" }).at(-1)!);
    await waitFor(() =>
      expect(revoke).toHaveBeenCalledWith("https://chatgpt.com/oauth/codex/client.json", "default"),
    );
  });

  it("lists a ChatGPT desktop sign-in without a request as waiting, not connected", async () => {
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      signIns: [
        {
          client_id: "https://chatgpt.com/oauth/codex/client.json",
          client_name: "Codex",
          signed_in_at: new Date().toISOString(),
          last_used_at: null,
          profile: "default",
        } as SignedInApp,
      ],
    });
    mount();
    expect(await screen.findByText(`0 of ${CLIENTS.length} connected`)).toBeInTheDocument();
    await waitFor(() => expect(row(CHATGPT_DESKTOP_LABEL)).toHaveTextContent("Waiting for first use"));
    expect(row(CHATGPT_DESKTOP_LABEL)).not.toHaveTextContent("Connected");
  });

  it("asks to replace a desktop key palaia can no longer show, then shows the new Authorization value", async () => {
    stub({ tokens: [key("Codex")] });
    vi.spyOn(api, "createToken").mockResolvedValue({
      token: "plt_new",
      info: key("Codex", { id: "t-new" }),
    });
    vi.spyOn(api, "revokeToken").mockResolvedValue(undefined as never);
    mount("/apps?app=codex");
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText(/paste the new Authorization value into ChatGPT/)).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Replace access key" }));
    expect(await screen.findByText(/replace the Authorization value in ChatGPT/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Replace access key" }).at(-1)!);
    expect(await within(panel).findByText("Bearer plt_new")).toBeInTheDocument();
    expect(within(panel).getByRole("tab", { name: "Desktop settings", selected: true })).toBeInTheDocument();
  });

  // Issue 703: Claude Code signs in with the palaia account where this
  // palaia's sign-in is on — and its row says so, though it has no key.
  it("lets Claude Code sign in on a palaia with sign-in, and shows it connected", async () => {
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      signIns: [
        {
          client_id: CLAUDE_CODE_CLIENT_ID,
          client_name: "Claude Code",
          profile: "default",
          signed_in_at: new Date(Date.now() - 180_000).toISOString(),
        },
      ],
    });
    mount();

    await waitFor(() => expect(row("Claude Code CLI")).toHaveTextContent("Connected"));
    expect(row("Claude Code CLI")).toHaveTextContent("Signs in with your palaia account");
    expect(screen.getByText(`1 of ${CLIENTS.length} connected`)).toBeInTheDocument();
    expect(screen.getAllByRole("rowheader")[1]).toHaveAccessibleName("Claude Code CLI");
    const panel = await openApp("Claude Code CLI");
    expect(await within(panel).findByText("Signed in 3 min ago")).toBeInTheDocument();
  });

  // Issue 589: a signed-in app's last request shows like an access key's.
  it("shows when a signed-in Claude Code last made a request", async () => {
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      signIns: [
        {
          client_id: CLAUDE_CODE_CLIENT_ID,
          client_name: "Claude Code",
          profile: "default",
          signed_in_at: new Date(Date.now() - 3_600_000).toISOString(),
          last_used_at: new Date(Date.now() - 120_000).toISOString(),
        },
      ],
    });
    mount();

    await waitFor(() => expect(row("Claude Code CLI")).toHaveTextContent("Connected"));
    expect(row("Claude Code CLI")).toHaveTextContent("Signs in with your palaia account");
    expect(row("Claude Code CLI")).toHaveTextContent("2 min ago");
  });

  it("shows every other signed-in app too: cloud apps, the Claude Desktop extension, unknown ones", async () => {
    const at = new Date(Date.now() - 3_600_000).toISOString();
    const app = (client_id: string, client_name: string, host: string): SignedInApp => ({
      client_id,
      client_name,
      profile: "default",
      signed_in_at: at,
      last_used_at: new Date(Date.now() - 120_000).toISOString(),
      redirect_hosts: [host],
    });
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      signIns: [
        app("dcr_1", "Claude", "claude.ai"),
        app("https://chatgpt.com/oauth/client.json", "ChatGPT", "chatgpt.com"),
        app("dcr_2", "palaia-proxy", "127.0.0.1"),
        // Its name alone makes no app Claude.
        app("dcr_3", "Claude", "notclaude.ai"),
      ],
    });
    mount();

    expect(await screen.findByText(`4 of ${CLIENTS.length} connected`)).toBeInTheDocument();
    for (const name of ["Claude", "ChatGPT", "Claude Desktop", "Any other AI app"]) {
      expect(row(name)).toHaveTextContent("Connected");
      expect(row(name)).toHaveTextContent("2 min ago");
    }
    expect(row("Grok")).toHaveTextContent("Not connected");

    const revoke = vi.spyOn(api, "revokeSignIn").mockResolvedValue({ revoked: 1 });
    const panel = await openApp("Claude");
    fireEvent.click(within(panel).getByRole("button", { name: "Sign out" }));
    fireEvent.click(
      within(await screen.findByRole("dialog", { name: "Sign Claude out?" })).getByRole("button", { name: "Sign out" }),
    );
    await waitFor(() => expect(revoke).toHaveBeenCalledWith("dcr_1", "default"));
    await waitFor(() => expect(row("Claude")).toHaveTextContent("Not connected"));
  });

  it("moves a signed-out Claude Code back to the available apps", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com" });
    // As the hub does it: a revoked sign-in is gone from the list. Right after
    // signing out, the panel asks for the list again to wait for a new sign-in;
    // a list that still held the old one put it back (issue 747).
    let listed: SignedInApp[] = [
      {
        client_id: CLAUDE_CODE_CLIENT_ID,
        client_name: "Claude Code",
        profile: "default",
        signed_in_at: new Date(Date.now() - 180_000).toISOString(),
      },
    ];
    const look = vi.spyOn(api, "listSignIns").mockImplementation(async () => listed);
    vi.spyOn(api, "revokeSignIn").mockImplementation(async () => {
      listed = [];
      return { revoked: 1 };
    });
    mount();
    await waitFor(() => expect(row("Claude Code CLI")).toHaveTextContent("Connected"));

    const panel = await openApp("Claude Code CLI");
    fireEvent.click(await within(panel).findByRole("button", { name: "Sign out" }));
    const confirm = screen.getByRole("dialog", { name: "Sign Claude Code CLI out?" });
    const asked = look.mock.calls.length;
    fireEvent.click(within(confirm).getByRole("button", { name: "Sign out" }));

    // The panel's next look for a sign-in has been answered and shown.
    await waitFor(() => expect(look.mock.calls.length).toBeGreaterThan(asked));
    await act(async () => {
      await look.mock.results[asked]?.value;
    });
    expect(row("Claude Code CLI")).not.toHaveTextContent("Connected");
    expect(screen.getByText(`0 of ${CLIENTS.length} connected`)).toBeInTheDocument();
  });

  it("offers Claude Code the sign-in only under an https sign-in address", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com", signIns: [] });
    const first = mount("/apps?app=claude-code-cli");
    const panel = await screen.findByRole("dialog", { name: "Claude Code CLI" });
    expect(
      // (The matcher reads the command's line breaks as spaces.)
      await within(panel).findByText(/claude mcp add --transport http --scope user palaia https:\/\/palaia\.example\.com\/mcp\/default\/ claude mcp login palaia$/),
    ).toBeInTheDocument();
    // An entry from the old command, for one folder, wins there: the page says so.
    expect(within(panel).getByText(/for one folder only\? Paste this once in that folder too/)).toBeInTheDocument();
    first.unmount();

    vi.restoreAllMocks();
    stub({ mode: "cloud", issuer: "http://palaia.local:8420", signIns: [] });
    mount("/apps?app=claude-code-cli");
    const keyPanel = await screen.findByRole("dialog", { name: "Claude Code CLI" });
    expect(await within(keyPanel).findByRole("button", { name: "Create access key" })).toBeInTheDocument();
    expect(within(keyPanel).queryByText(/claude mcp login/)).not.toBeInTheDocument();
  });

  it("gives a cloud app its address once Cloud mode has sign-in for AI apps", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com" });
    mount();

    // The Claude app and claude.ai share one cloud entry ("Claude", issue 565).
    const panel = await openApp("Claude");

    expect(row("Claude")).toHaveTextContent("Signs in with your palaia account");
    expect(screen.getByText("https://palaia.example.com/mcp/default")).toBeInTheDocument();
    // Issue 734: as in the setup, when to pick it, and what the address names.
    expect(
      within(panel).getByText("For Claude on the web, in Claude Desktop and on your phone."),
    ).toBeInTheDocument();
    expect(
      within(panel).getByText(
        "“default” in the address is palaia's default tool set, not a memory. It includes all " +
          "your memories, unless you change that under Settings › Advanced.",
      ),
    ).toBeInTheDocument();
  });

  it("names another tool set in the address as a tool set, not a memory (issue 734)", async () => {
    stub({
      mode: "cloud",
      issuer: "https://palaia.example.com",
      profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE],
    });
    mount();
    const panel = await openApp("Claude");

    fireEvent.change(within(panel).getByLabelText("Tool set"), { target: { value: "codex-only" } });

    expect(within(panel).getByText("https://palaia.example.com/mcp/codex-only")).toBeInTheDocument();
    expect(
      within(panel).getByText(
        "“codex-only” in the address is a tool set, not a memory. Settings › Advanced shows " +
          "which memories it includes.",
      ),
    ).toBeInTheDocument();
    expect(within(panel).queryByText(/default tool set/)).not.toBeInTheDocument();
  });

  it("offers an Add to Claude link with only the public address, next to the copyable address", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com" });
    mount();

    const panel = await openApp("Claude");

    const button = within(panel).getByRole("link", { name: "Add to Claude" });
    expect(button).toHaveAttribute(
      "href",
      "https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=palaia" +
        "&connectorUrl=https%3A%2F%2Fpalaia.example.com%2Fmcp%2Fdefault",
    );
    expect(button).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
    expect(decodeURIComponent(button.getAttribute("href")!)).not.toContain(window.location.origin);
    // The copy-the-address way stays.
    expect(within(panel).getByText("https://palaia.example.com/mcp/default")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });

  it("has no Add to Claude link without cloud access, and none for ChatGPT", async () => {
    stub({ mode: "locked" });
    mount();
    const panel = await openApp("Claude");
    expect(within(panel).getByText("Claude needs Cloud mode")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Add to Claude" })).not.toBeInTheDocument();

    vi.restoreAllMocks();
    stub({ mode: "cloud", issuer: "https://palaia.example.com" });
    mount("/apps?app=chatgpt");
    expect(await screen.findByRole("dialog", { name: "ChatGPT" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Add to Claude" })).not.toBeInTheDocument();
  });

  it("an app's panel has its own address and starts at Create access key", async () => {
    stub();
    mount("/apps?app=claude-code-cli");

    const panel = await screen.findByRole("dialog", { name: "Claude Code CLI" });
    expect(within(panel).getByRole("button", { name: /create access key/i })).toBeInTheDocument();

    fireEvent.click(within(panel).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("an error loading the apps is an error, never an empty list", async () => {
    stub({ tokens: new ApiError("/api/auth/tokens", 500, { detail: "database is locked" }) });
    mount();

    expect(await screen.findByText("Couldn't load your AI apps")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText(/connected$/)).not.toBeInTheDocument();
  });

  it("updates an app's row when its access key is revoked", async () => {
    stub({ tokens: [key("Claude Code CLI", { last_used_at: new Date().toISOString() })] });
    vi.spyOn(api, "revokeToken").mockResolvedValue(undefined);
    mount();

    await waitFor(() => expect(row("Claude Code CLI")).toHaveTextContent("Connected"));
    await openApp("Claude Code CLI");
    fireEvent.click(await screen.findByRole("button", { name: "Revoke access" }));
    fireEvent.click(
      within(screen.getByRole("dialog", { name: /revoke access/i })).getByRole("button", { name: "Revoke access" }),
    );

    await waitFor(() => expect(row("Claude Code CLI")).toHaveTextContent("Not connected"));
  });
});

describe("Claude Desktop — the one-click extension (SPEC-306)", () => {
  it("mentions a new access key only for the extension that carries one (issue 1059)", async () => {
    const steps = async () => {
      await openApp("Claude Desktop");
      return screen.findByTestId("desktop-install-steps");
    };
    stub({ signInActive: false });
    let view = mount();
    const keySteps = await steps();
    await waitFor(() =>
      expect(keySteps).toHaveTextContent(
        "Claude Desktop shows palaia’s address and a new access key. Click Install.",
      ),
    );
    view.unmount();

    vi.restoreAllMocks();
    stub({ signInActive: true });
    view = mount();
    const signInSteps = await steps();
    await waitFor(() => expect(signInSteps).toHaveTextContent("a browser window opens"));
    expect(signInSteps).not.toHaveTextContent("access key");
    view.unmount();

    vi.restoreAllMocks();
    stub({ signInActive: null });
    mount();
    expect(await steps()).toHaveTextContent("Without palaia’s sign-in the file brings a new access key");
  });

  it("says the extension is only needed without cloud access (issue 734)", async () => {
    stub({ mode: "locked" });
    const privateHub = mount();
    const panel = await openApp("Claude Desktop");
    expect(
      within(panel).getByText("For Claude Desktop without cloud access."),
    ).toBeInTheDocument();
    privateHub.unmount();

    vi.restoreAllMocks();
    stub({ mode: "cloud", issuer: "https://palaia.example.com" });
    mount();
    const cloudPanel = await openApp("Claude Desktop");
    expect(
      within(cloudPanel).getByText("Only needed without cloud access."),
    ).toBeInTheDocument();
  });

  it("downloads a real extension on click, for the tool set picked under Advanced", async () => {
    stub({ profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE] });
    const download = vi
      .spyOn(api, "downloadFile")
      .mockResolvedValue({ blob: new Blob(["fake mcpb bytes"]), filename: "palaia.mcpb" });
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    mount();
    await openApp("Claude Desktop");
    fireEvent.change(await screen.findByLabelText("Tool set"), { target: { value: "codex-only" } });
    fireEvent.click(screen.getByRole("button", { name: /download extension/i }));

    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    expect(String(download.mock.calls[0]![0])).toContain("/api/connect/mcpb?profile=codex-only");
    await waitFor(() => expect(clickSpy).toHaveBeenCalledTimes(1));
  });

  it("closes without asking after a tool set was picked: there is nothing to save (issue 1428)", async () => {
    stub({ profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE] });
    const download = vi
      .spyOn(api, "downloadFile")
      .mockResolvedValue({ blob: new Blob(["bytes"]), filename: "palaia.mcpb" });
    mount();
    const panel = await openApp("Claude Desktop");
    const picker = await within(panel).findByRole("combobox");
    fireEvent.focusIn(picker);
    fireEvent.change(picker, { target: { value: "codex-only" } });
    fireEvent.click(within(panel).getByRole("button", { name: /download extension/i }));
    await waitFor(() => expect(download).toHaveBeenCalled());

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  /** A hub that makes a new access key for every extension download (no
   * sign-in server: `mcpb/routes.py`), and revokes what it is told to. */
  function desktopHub(initial: TokenInfo[]) {
    const keys = initial.map((k) => ({ ...k }));
    stub();
    vi.spyOn(api, "listTokens").mockImplementation(async () => keys.map((k) => ({ ...k })));
    vi.spyOn(api, "downloadFile").mockImplementation(async () => {
      keys.push(key("Claude Desktop", { id: `t-download-${keys.length}` }));
      return { blob: new Blob(["fake mcpb bytes"]), filename: "palaia.mcpb" };
    });
    const revoke = vi.spyOn(api, "revokeToken").mockImplementation(async (id: string) => {
      const found = keys.find((k) => k.id === id);
      if (found) found.revoked_at = new Date().toISOString();
    });
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => {} }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    return { keys, revoke };
  }

  it("revoking stops every extension, also one downloaded after the page loaded", async () => {
    const hub = desktopHub([key("Claude Desktop", { id: "t-old" })]);

    mount();
    await openApp("Claude Desktop");
    fireEvent.click(await screen.findByRole("button", { name: /download extension/i }));
    await waitFor(() => expect(hub.keys).toHaveLength(2));
    fireEvent.click(await screen.findByRole("button", { name: "Revoke access" }));
    fireEvent.click(
      within(screen.getByRole("dialog", { name: /revoke access/i })).getByRole("button", { name: "Revoke access" }),
    );

    await waitFor(() => expect(hub.keys.every((k) => k.revoked_at !== null)).toBe(true));
    expect(hub.revoke).toHaveBeenCalledWith("t-download-1");
  });

  it("offers Revoke access right after the first download", async () => {
    desktopHub([]);

    mount();
    await openApp("Claude Desktop");
    expect(screen.queryByRole("button", { name: "Revoke access" })).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /download extension/i }));

    expect(await screen.findByRole("button", { name: "Revoke access" })).toBeInTheDocument();
  });

  it("shows palaia's own reason when it cannot build one", async () => {
    stub();
    vi.spyOn(api, "downloadFile").mockRejectedValue(
      new ApiError("/api/connect/mcpb", 501, { detail: "no client-authentication method is configured" }),
    );

    mount();
    await openApp("Claude Desktop");
    fireEvent.click(await screen.findByRole("button", { name: /download extension/i }));

    expect(await screen.findByText(/no client-authentication method is configured/i)).toBeInTheDocument();
  });
});

/** principles.md §0.1: no protocol word in a label, heading, button, pill or option. */
describe("AI apps copy — no jargon in the surface", () => {
  const BANNED = [/\bmcp\b/i, /\boauth\b/i, /\btoken\b/i, /\bprofile\b/i, /\bendpoint\b/i, /\bvault\b/i, /\bbearer\b/i];

  it("no heading, button, pill or field label uses an implementation word", async () => {
    stub({ profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE] });
    mount("/apps?app=claude-code-cli");
    await screen.findByRole("button", { name: /create access key/i });

    const controls = [
      ...screen.queryAllByRole("heading"),
      ...screen.queryAllByRole("button"),
      ...screen.queryAllByRole("tab"),
      ...screen.queryAllByRole("columnheader"),
      ...Array.from(document.querySelectorAll(".pill, .card__title, .field__label, summary, option, caption")),
    ];
    expect(controls.length).toBeGreaterThan(10);
    for (const element of controls) {
      const text = element.textContent ?? "";
      for (const pattern of BANNED) expect(text, text).not.toMatch(pattern);
    }
  });
});

describe("AI apps accessibility", () => {
  async function seriousViolations(): Promise<string[]> {
    const results = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
    const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    return serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`);
  }

  it("the table and the connect panel have no serious axe-core violations", async () => {
    stub({ profiles: [DEFAULT_PROFILE, CODEX_ONLY_PROFILE] });
    vi.spyOn(api, "createToken").mockResolvedValue({ info: key("Codex"), token: "plt_desk" });
    mount();
    await screen.findByRole("rowheader", { name: CHATGPT_DESKTOP_LABEL });
    fireEvent.click(within(row(CHATGPT_DESKTOP_LABEL)).getByRole("button"));
    fireEvent.click(await screen.findByRole("button", { name: "Create access key" }));
    await screen.findByRole("tablist");
    fireEvent.click(screen.getByText("More options", { selector: "summary" }));

    expect(await seriousViolations()).toEqual([]);
  });

  it("the sign-in panel has no serious axe-core violations", async () => {
    stub({ mode: "cloud", issuer: "https://palaia.example.com", signIns: [] });
    mount("/apps?app=claude-code-cli");
    await screen.findByText(/claude mcp login palaia$/);
    fireEvent.click(screen.getByText("More options", { selector: "summary" }));

    expect(await seriousViolations()).toEqual([]);
  });
});
