import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  GatewayUpstream,
  InstalledAddon,
  MarketEntry,
  PlanPreview,
  UpstreamSignIn,
  UpstreamSignInOptions,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { BrowserLocaleProvider } from "../lib/LocaleProvider";
import { Marketplace } from "./Marketplace";

const NEEDED: UpstreamSignIn = {
  key: "notes",
  state: "sign_in_needed",
  issuer: null,
  scopes: [],
  step_up_scopes: [],
  expires_at: null,
  client: null,
  detail: "Sign-in needed — sign in to it on the Add-ons page.",
  acts_as_owner: true,
};

const SIGNED_IN: UpstreamSignIn = {
  ...NEEDED,
  state: "signed_in",
  issuer: "https://auth.example.com",
  scopes: ["notes:read"],
  client: "dynamic",
  detail: "Signed in.",
};

const NOTES: InstalledAddon = {
  upstream_key: "notes",
  entry_id: "acme.notes",
  name: "Notes",
  kind: "remote",
  provenance: "manual",
  installed_ref: "https://notes.example.com/mcp",
  current_ref: "https://notes.example.com/mcp",
  update_available: false,
  up: false,
  status: NEEDED.detail,
  profiles: ["default"],
  installed_at: 1,
  screen: false,
  settings: {},
  sign_in: NEEDED,
};

const OPTIONS: UpstreamSignInOptions = {
  key: "notes",
  issuer: "https://auth.example.com",
  resource: "https://notes.example.com/mcp",
  offered_scopes: ["notes:read", "notes:write", "admin"],
  default_scopes: ["notes:read", "notes:write"],
  registration: "dynamic",
  redirect_uri: "http://127.0.0.1:47863/palaia/oauth/callback",
  paste_redirect_uri: "http://127.0.0.1:47863/palaia/oauth/callback",
  return_via: "paste",
};

const AUTHORIZE = "https://auth.example.com/authorize?state=s1";

function mount(initialPath = "/add-ons") {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[initialPath]}>
        <Marketplace />
      </MemoryRouter>
    </ToastProvider>,
    { wrapper: BrowserLocaleProvider },
  );
}

function mockPage(installed: InstalledAddon[], upstreams: GatewayUpstream[] = []) {
  vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
  vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
  const list = vi.spyOn(api, "listInstalledAddons").mockResolvedValue(installed);
  vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue(upstreams);
  return list;
}

/** The tab the service's page opens in; `null` when the browser blocks it. */
function stubTab(blocked = false) {
  const tab = {
    opener: window as unknown,
    closed: false,
    document: { title: "", body: { textContent: "" } },
    location: { replace: vi.fn() },
    close: vi.fn(),
  };
  const open = vi.spyOn(window, "open").mockReturnValue(blocked ? null : (tab as unknown as Window));
  return { tab, open };
}

beforeEach(() => {
  vi.spyOn(window, "focus").mockImplementation(() => undefined);
  stubTab(true);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("signing in to an outside server (SPEC-706)", () => {
  it("asks for the chosen access, then finishes with the pasted address", async () => {
    const list = mockPage([NOTES]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(OPTIONS);
    const start = vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
      authorization_url: AUTHORIZE,
      redirect_uri: OPTIONS.redirect_uri,
      return_via: "paste",
      expires_at: 0,
    });
    const complete = vi.spyOn(api, "completeUpstreamSignIn").mockResolvedValue(SIGNED_IN);

    mount();
    expect(await screen.findByText("Sign-in needed")).toBeInTheDocument();
    // Not "Not running" next to it: the reason it does not run is the sign-in.
    expect(screen.queryByText("Not running")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    expect(await within(dialog).findByText(/acts as you/i)).toBeInTheDocument();
    const read = within(dialog).getByRole("checkbox", { name: "notes:read" });
    const write = within(dialog).getByRole("checkbox", { name: "notes:write" });
    const admin = within(dialog).getByRole("checkbox", { name: "admin" });
    expect(read).toBeChecked();
    expect(write).toBeChecked();
    // Offered but not asked for: never preselected.
    expect(admin).not.toBeChecked();

    fireEvent.click(write);
    fireEvent.change(within(dialog).getByLabelText(/more access, by name/i), {
      target: { value: "  tags:read   notes:read " },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign in" }));

    // The issuer the dialog showed goes along: the hub refuses another one.
    await waitFor(() =>
      expect(start).toHaveBeenCalledWith(
        "notes",
        ["notes:read", "tags:read"],
        { issuer: OPTIONS.issuer, resource: OPTIONS.resource },
        false,
      ),
    );
    const link = await within(dialog).findByRole("link", { name: "Open the sign-in page" });
    expect(link).toHaveAttribute("href", AUTHORIZE);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toContain("noopener");

    const finish = within(dialog).getByRole("button", { name: "Finish sign-in" });
    expect(finish).toBeDisabled();
    const landed = "http://127.0.0.1:47863/palaia/oauth/callback?code=c1&state=s1";
    fireEvent.change(within(dialog).getByLabelText(/address after signing in/i), {
      target: { value: ` ${landed} ` },
    });
    fireEvent.click(finish);

    await waitFor(() => expect(complete).toHaveBeenCalledWith("notes", landed));
    expect(await screen.findByText("Signed in to Notes. Its tools work now.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Sign in to Notes" })).not.toBeInTheDocument(),
    );
    expect(list.mock.calls.length).toBeGreaterThan(1);
  });

  it("starts over after the hub refuses a pasted address", async () => {
    mockPage([NOTES]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(OPTIONS);
    vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
      authorization_url: AUTHORIZE,
      redirect_uri: OPTIONS.redirect_uri,
      return_via: "paste",
      expires_at: 0,
    });
    vi.spyOn(api, "completeUpstreamSignIn").mockRejectedValue(
      new ApiError("/api/gateway/upstreams/notes/sign-in/complete", 400, {
        detail: "this sign-in is unknown or already used — start it again",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
    fireEvent.change(await within(dialog).findByLabelText(/address after signing in/i), {
      target: { value: "http://127.0.0.1:47863/palaia/oauth/callback?code=c&state=x" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Finish sign-in" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/already used/);
    // The flow is burnt: back to choosing access, not a second paste.
    expect(within(dialog).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/address after signing in/i)).not.toBeInTheDocument();
  });

  it("checks the sign-in when the service's page returns to palaia by itself", async () => {
    mockPage([NOTES]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue({
      ...OPTIONS,
      return_via: "dashboard",
      redirect_uri: "https://hub.example.com/api/gateway/upstream-oauth/callback",
    });
    vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
      authorization_url: AUTHORIZE,
      redirect_uri: "https://hub.example.com/api/gateway/upstream-oauth/callback",
      return_via: "dashboard",
      expires_at: 4711,
    });
    const state = vi
      .spyOn(api, "finishUpstreamSignIn")
      .mockResolvedValueOnce({ waiting: true, sign_in: NEEDED })
      .mockResolvedValue({ waiting: false, sign_in: SIGNED_IN });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
    await within(dialog).findByRole("link", { name: "Open the sign-in page" });
    expect(within(dialog).queryByLabelText(/address after signing in/i)).not.toBeInTheDocument();

    await waitFor(() => {
      if (state.mock.calls.length === 0) fireEvent.focus(window);
      expect(state).toHaveBeenCalledTimes(1);
      // Which sign-in it waits for: one replaced or refused is told apart.
      expect(state).toHaveBeenCalledWith("notes", 4711);
    });
    expect(dialog).toBeInTheDocument();

    await waitFor(() => {
      fireEvent.focus(window);
      expect(screen.getByText("Signed in to Notes. Its tools work now.")).toBeInTheDocument();
    });
  });

  async function startPublic() {
    mockPage([NOTES]);
    const back = {
      return_via: "public" as const,
      redirect_uri: "https://hub.example.com/oauth/upstream/callback",
    };
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue({ ...OPTIONS, ...back });
    vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
      authorization_url: AUTHORIZE,
      expires_at: 0,
      ...back,
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
    await within(dialog).findByRole("link", { name: "Open the sign-in page" });
    return dialog;
  }

  it("finishes without a click once the browser came back to the public address", async () => {
    const finish = vi
      .spyOn(api, "finishUpstreamSignIn")
      .mockResolvedValueOnce({ waiting: true, sign_in: NEEDED })
      .mockResolvedValue({ waiting: false, sign_in: SIGNED_IN });
    const dialog = await startPublic();
    expect(within(dialog).queryByLabelText(/address after signing in/i)).not.toBeInTheDocument();

    // Nothing is clicked and no focus event comes: the dialog asks itself.
    expect(
      await screen.findByText("Signed in to Notes. Its tools work now.", undefined, {
        timeout: 8000,
      }),
    ).toBeInTheDocument();
    expect(finish).toHaveBeenCalledTimes(2);
  }, 10_000);

  it("opens the service's page with the click, and closes it once signed in", async () => {
    const { tab, open } = stubTab();
    const finish = vi
      .spyOn(api, "finishUpstreamSignIn")
      .mockResolvedValue({ waiting: true, sign_in: NEEDED });
    mockPage([NOTES]);
    const back = {
      return_via: "public" as const,
      redirect_uri: "https://hub.example.com/oauth/upstream/callback",
    };
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue({ ...OPTIONS, ...back });
    // The tab is there before the hub answers: later the browser blocks it.
    const start = vi.spyOn(api, "startUpstreamSignIn").mockImplementation(async () => {
      expect(open).toHaveBeenCalledTimes(1);
      return { authorization_url: AUTHORIZE, expires_at: 0, ...back };
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));
    expect(await within(dialog).findByText(/tab that just opened/)).toBeInTheDocument();
    expect(start).toHaveBeenCalledTimes(1);
    expect(tab.location.replace).toHaveBeenCalledExactlyOnceWith(AUTHORIZE);
    // The service's page gets no handle to the dashboard.
    expect(tab.opener).toBeNull();
    expect(tab.close).not.toHaveBeenCalled();

    finish.mockResolvedValue({ waiting: false, sign_in: SIGNED_IN });
    await waitFor(() => {
      fireEvent.focus(window);
      expect(tab.close).toHaveBeenCalled();
    });
  });

  it("starts over when the hub refuses the returned answer, not when it can't be reached", async () => {
    const finish = vi
      .spyOn(api, "finishUpstreamSignIn")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockRejectedValue(
        new ApiError("/api/gateway/upstreams/notes/sign-in/finish", 400, {
          detail: "the service refused access",
        }),
      );
    const dialog = await startPublic();

    // The page listens only once React has run its effects after the render.
    await waitFor(() => {
      if (finish.mock.calls.length === 0) fireEvent.focus(window);
      expect(finish).toHaveBeenCalledTimes(1);
    });
    expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open the sign-in page" })).toBeInTheDocument();

    await waitFor(() => {
      fireEvent.focus(window);
      expect(within(dialog).getByRole("alert")).toHaveTextContent(/refused access/);
    });
    expect(within(dialog).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("switches to the pasted address when the service's page refuses the return address", async () => {
    vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: true, sign_in: NEEDED });
    const dialog = await startPublic();
    const start = vi.spyOn(api, "startUpstreamSignIn").mockResolvedValue({
      authorization_url: `${AUTHORIZE}2`,
      redirect_uri: OPTIONS.redirect_uri,
      return_via: "paste",
      expires_at: 0,
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Paste the address instead" }));
    expect(await within(dialog).findByLabelText(/address after signing in/i)).toBeInTheDocument();
    expect(start.mock.lastCall?.[3]).toBe(true);
    expect(within(dialog).getByRole("link", { name: "Open the sign-in page" })).toHaveAttribute(
      "href",
      `${AUTHORIZE}2`,
    );
  });

  it("says why the pasted address can't be used either, and keeps waiting", async () => {
    vi.spyOn(api, "finishUpstreamSignIn").mockResolvedValue({ waiting: true, sign_in: NEEDED });
    const dialog = await startPublic();
    vi.spyOn(api, "startUpstreamSignIn").mockRejectedValue(
      new ApiError("/x", 400, { detail: "the service refused to register palaia" }),
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Paste the address instead" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/refused to register/);
    expect(within(dialog).getByRole("link", { name: "Open the sign-in page" })).toBeInTheDocument();
  });

  it("registers an own client with the pasted address when the service takes no other", async () => {
    mockPage([NOTES]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue({
      ...OPTIONS,
      registration: "needs-client",
      return_via: "dashboard",
      redirect_uri: "https://hub.example.com/cb",
    });
    const save = vi.spyOn(api, "setUpstreamSignInClient").mockResolvedValue(NEEDED);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    const shown = await within(dialog).findByTestId("redirect-uri");
    expect(shown).toHaveTextContent("https://hub.example.com/cb");
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /does not accept this address/ }));
    expect(shown).toHaveTextContent(OPTIONS.paste_redirect_uri);
    fireEvent.change(within(dialog).getByLabelText("Client ID"), { target: { value: "my-id" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save client" }));
    await waitFor(() => expect(save.mock.lastCall?.[4]).toBe(true));
  });

  it("shows the address an own client returns to, and that the dashboard is elsewhere", async () => {
    mockPage([NOTES]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue({
      ...OPTIONS,
      registration: "pre-registered",
      return_via: "dashboard",
      redirect_uri: "https://old.example.com/cb",
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    expect(await within(dialog).findByText("https://old.example.com/cb")).toBeInTheDocument();
    expect(within(dialog).getByText(/open at another address now/)).toBeInTheDocument();
  });

  it("asks for a client the owner registers when the service lets palaia not register itself", async () => {
    mockPage([NOTES]);
    const options = vi
      .spyOn(api, "getUpstreamSignInOptions")
      .mockResolvedValueOnce({ ...OPTIONS, registration: "needs-client" })
      .mockResolvedValue({ ...OPTIONS, registration: "pre-registered" });
    const save = vi.spyOn(api, "setUpstreamSignInClient").mockResolvedValue(NEEDED);
    const start = vi.spyOn(api, "startUpstreamSignIn");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    expect(await within(dialog).findByTestId("redirect-uri")).toHaveTextContent(
      OPTIONS.redirect_uri,
    );
    expect(within(dialog).queryByRole("button", { name: "Sign in" })).toBeNull();

    fireEvent.change(within(dialog).getByLabelText("Client ID"), { target: { value: " my-id " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save client" }));

    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("notes", "my-id", null, {
        issuer: OPTIONS.issuer,
        resource: OPTIONS.resource,
      }, false),
    );
    expect(
      await within(dialog).findByText(/signs in with the client you registered/i),
    ).toBeInTheDocument();
    expect(options).toHaveBeenCalledTimes(2);
    expect(within(dialog).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(start).not.toHaveBeenCalled();
  });

  it("shows what more access a server asked for, and signs out after confirming", async () => {
    mockPage([
      {
        ...NOTES,
        sign_in: { ...SIGNED_IN, state: "step_up_needed", step_up_scopes: ["notes:write"] },
      },
      { ...NOTES, upstream_key: "other", name: "Other", up: true, sign_in: SIGNED_IN },
    ]);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(OPTIONS);
    const signOut = vi.spyOn(api, "signOutOfUpstream").mockResolvedValue();

    mount();
    expect(await screen.findByText("Asks for more access")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    expect(await within(dialog).findByText(/asked for more access than you allowed/i)).toHaveTextContent(
      "notes:write",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // Both hold a sign-in, so both offer to end it; Other comes second.
    const signOuts = screen.getAllByRole("button", { name: "Sign out" });
    expect(signOuts).toHaveLength(2);
    fireEvent.click(signOuts[1]);
    const confirm = await screen.findByRole("dialog", { name: "Sign out of Other?" });
    expect(signOut).not.toHaveBeenCalled();
    fireEvent.click(within(confirm).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalledWith("other"));
  });

  it("offers to sign out while a server asks for more access", async () => {
    mockPage([
      {
        ...NOTES,
        sign_in: { ...SIGNED_IN, state: "step_up_needed", step_up_scopes: ["notes:write"] },
      },
    ]);
    const signOut = vi.spyOn(api, "signOutOfUpstream").mockResolvedValue();

    mount();
    expect(await screen.findByText("Asks for more access")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    const confirm = await screen.findByRole("dialog", { name: "Sign out of Notes?" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalledWith("notes"));
  });

  it("shows where a server signs in now when it changed after the dialog opened", async () => {
    mockPage([NOTES]);
    const moved = { ...OPTIONS, issuer: "https://other.example.net" };
    const options = vi
      .spyOn(api, "getUpstreamSignInOptions")
      .mockResolvedValueOnce(OPTIONS)
      .mockResolvedValue(moved);
    const start = vi.spyOn(api, "startUpstreamSignIn").mockRejectedValueOnce(
      new ApiError("/api/gateway/upstreams/notes/sign-in/start", 409, {
        detail: "https://notes.example.com/mcp now signs in at https://other.example.net",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Sign in" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/now signs in at/);
    await waitFor(() => expect(options).toHaveBeenCalledTimes(2));
    expect(await within(dialog).findByText(moved.issuer)).toBeInTheDocument();
    // Nothing started: the owner confirms the new issuer by starting again.
    expect(within(dialog).queryByRole("link", { name: "Open the sign-in page" })).toBeNull();
    start.mockResolvedValue({
      authorization_url: AUTHORIZE,
      redirect_uri: OPTIONS.redirect_uri,
      return_via: "paste",
      expires_at: 0,
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign in" }));
    await waitFor(() =>
      expect(start).toHaveBeenLastCalledWith(
        "notes",
        ["notes:read", "notes:write"],
        { issuer: moved.issuer, resource: moved.resource },
        false,
      ),
    );
  });

  it("shows where a server signs in now when saving a client meets a change", async () => {
    mockPage([NOTES]);
    const moved: UpstreamSignInOptions = {
      ...OPTIONS,
      issuer: "https://other.example.net",
      registration: "dynamic",
    };
    const options = vi
      .spyOn(api, "getUpstreamSignInOptions")
      .mockResolvedValueOnce({ ...OPTIONS, registration: "needs-client" })
      .mockResolvedValue(moved);
    vi.spyOn(api, "setUpstreamSignInClient").mockRejectedValue(
      new ApiError("/api/gateway/upstreams/notes/sign-in/client", 409, {
        detail: "https://notes.example.com/mcp now signs in at https://other.example.net",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign in to Notes" });
    fireEvent.change(await within(dialog).findByLabelText("Client ID"), {
      target: { value: "my-id" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save client" }));

    await waitFor(() => expect(options).toHaveBeenCalledTimes(2));
    expect(await within(dialog).findByText(moved.issuer)).toBeInTheDocument();
    // The message stays although the client form is gone with the new answer.
    expect(within(dialog).getByRole("alert")).toHaveTextContent(/now signs in at/);
  });

  it("lists a server connected by hand that needs a sign-in", async () => {
    mockPage(
      [],
      [
        {
          key: "hand",
          kind: "http",
          display_name: "Hand-connected",
          up: false,
          sign_in: { ...NEEDED, key: "hand" },
        } as GatewayUpstream,
      ],
    );

    mount();
    const others = await screen.findByTestId("other-sign-ins");
    expect(within(others).getByText("Hand-connected")).toBeInTheDocument();
    expect(within(others).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("says a sign-in follows before installing, then opens it right after", async () => {
    const entry: MarketEntry = {
      id: "acme.notes",
      name: "Notes",
      one_liner: "Notes on a service.",
      kind: "remote",
      source: { type: "url", value: "https://notes.example.com/mcp" },
      config_schema: null,
      permissions: [],
      maintainer: "someone",
      verified: false,
      provenance: "manual",
    };
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [entry], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue([]);
    const plan: PlanPreview = {
      kind: "http",
      url: "https://notes.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: null,
      sign_in: true,
      entry: entry,
      plan_hash: "h",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(plan);
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "t",
      expires_at: 0,
      preview: plan,
    });
    vi.spyOn(api, "installMarketEntry").mockResolvedValue(NOTES);
    vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(OPTIONS);

    mount("/add-ons?view=browse");
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    expect(await screen.findByTestId("install-sign-in")).toHaveTextContent(/acts as you/);
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByRole("dialog", { name: "Sign in to Notes" })).toBeInTheDocument();
    expect(screen.getByText("Notes is installed. Sign in to it to use it.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("tab", { name: "Installed" })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
  });

  it("says so once when the service's page returned here, as the hub reports it", async () => {
    mockPage([{ ...NOTES, up: true, sign_in: SIGNED_IN }]);
    const ask = vi.spyOn(api, "getUpstreamSignIn").mockResolvedValue(SIGNED_IN);

    mount("/add-ons?signed_in=notes");
    expect(await screen.findByText("Signed in.")).toBeInTheDocument();
    expect(ask).toHaveBeenCalledWith("notes");
  });

  it("speaks German in the sign-in dialog", async () => {
    vi.stubGlobal("navigator", { ...navigator, languages: ["de-DE"], language: "de-DE" });
    try {
      mockPage([NOTES]);
      vi.spyOn(api, "getUpstreamSignInOptions").mockResolvedValue(OPTIONS);
      mount();
      fireEvent.click(await screen.findByRole("button", { name: "Anmelden" }));
      const dialog = await screen.findByRole("dialog", { name: "Bei Notes anmelden" });
      expect(await within(dialog).findByText(/handeln als du/)).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
