import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { Credential, CredentialsOverview, ModeStatus } from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { Credentials } from "./Credentials";

const HF: Credential = {
  name: "higgsfield-api",
  purpose: "Video jobs.",
  preset: "higgsfield",
  fields: [
    { key: "key_id", label: "Key ID" },
    { key: "secret", label: "Key secret" },
  ],
  hosts: ["api.higgsfield.ai"],
  path_prefixes: ["/"],
  private_network: false,
  headers: [{ name: "Authorization", template: "Key {key_id}:{secret}" }],
  query_param: null,
  env: [{ name: "HF_KEY", placeholder: "palaia-higgsfield-api:palaia" }],
  rules: [
    {
      id: "r1",
      method: "POST",
      path_prefix: "/v1/",
      action: "limit",
      per_day: 20,
      used_today: 3,
    },
  ],
  grants: [],
  paused: false,
  size_limit_mb: 100,
  has_value: true,
  value_set_at: Date.now() / 1000 - 3600,
  created_at: Date.now() / 1000 - 7200,
  updated_at: Date.now() / 1000 - 3600,
  dashboard_url: "/settings/credentials?credential=higgsfield-api",
};

const OVERVIEW: CredentialsOverview = {
  credentials: [HF],
  presets: [
    {
      id: "bearer",
      label: "Bearer token",
      description: "A token.",
      fields: [{ key: "token", label: "Token" }],
      hosts: null,
      header: "Authorization",
      editable_header: false,
      query_param: null,
      editable_query_param: false,
      editable_env: true,
      env: [],
    },
    {
      id: "query",
      label: "Key in the URL",
      description: "A key in the address.",
      fields: [{ key: "key", label: "Key" }],
      hosts: null,
      header: null,
      editable_header: false,
      query_param: "api_key",
      editable_query_param: true,
      editable_env: true,
      env: [],
    },
    {
      id: "higgsfield",
      label: "Higgsfield API",
      description: "Higgsfield.",
      fields: HF.fields,
      hosts: ["api.higgsfield.ai"],
      header: "Authorization",
      editable_header: false,
      query_param: null,
      editable_query_param: false,
      editable_env: false,
      env: ["HF_KEY"],
    },
  ],
  devices: [{ id: "dev_laptop", name: "laptop", platform: "darwin-arm64" }],
  backup_password_set: true,
  backup_password_url: "/settings/backups",
  max_size_limit_mb: 1024,
};

const LOCKED_MODE: ModeStatus = {
  active_mode: "locked",
  configured_mode: "locked",
  restart_required: false,
  host: "127.0.0.1",
  auth_enabled: true,
  oauth_enabled: false,
  oauth_issuer: null,
  dashboard_require_sign_in: null,
  public_url: null,
  tunnel: null,
  fixed_by_environment: {},
};

function Shell() {
  return <Outlet context={undefined} />;
}

function mount(path = "/") {
  const router = createMemoryRouter(
    [{ path: "/", element: <Shell />, children: [{ index: true, element: <Credentials /> }] }],
    { initialEntries: [path] },
  );
  return render(
    <ToastProvider>
      <RouterProvider router={router} />
    </ToastProvider>,
  );
}

function stubApi(overview: CredentialsOverview = OVERVIEW) {
  vi.spyOn(api, "credentials").mockResolvedValue(overview);
  vi.spyOn(api, "credentialJournal").mockResolvedValue([
    {
      ts: Date.now() / 1000 - 60,
      credential: "higgsfield-api",
      caller_kind: "device",
      caller_id: "dev_laptop",
      caller_name: "laptop",
      method: "POST",
      host: "api.higgsfield.ai",
      path: "/v1/jobs",
      status: null,
      outcome: "refused",
      reason: "daily_limit",
      bytes_sent: 0,
      bytes_received: 0,
      via: "device",
    },
  ]);
  vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Credentials", () => {
  it("lists credentials with their state and the journal in plain words", async () => {
    stubApi();
    mount();
    expect((await screen.findAllByText("higgsfield-api")).length).toBe(2); // list and journal
    // Granted to nobody yet: the list says so.
    expect(screen.getByText("Nobody may use it")).toBeInTheDocument();
    expect(screen.getByText("today's limit is used up")).toBeInTheDocument();
  });

  it("never shows a value: the form is write-only and empty", async () => {
    stubApi();
    mount("/?credential=higgsfield-api");
    const secret = await screen.findByLabelText("Key secret");
    expect(secret).toHaveAttribute("type", "password");
    expect(secret).toHaveValue("");
    expect(screen.getByText(/never shown again/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace value" })).toBeDisabled();
  });

  it("replaces the value with every field at once", async () => {
    stubApi();
    const save = vi
      .spyOn(api, "setCredentialValue")
      .mockResolvedValue({ ...HF, value_set_at: Date.now() / 1000 });
    mount("/?credential=higgsfield-api");
    fireEvent.change(await screen.findByLabelText("Key ID"), { target: { value: "id-1" } });
    fireEvent.change(screen.getByLabelText("Key secret"), { target: { value: "sec-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Replace value" }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("higgsfield-api", { key_id: "id-1", secret: "sec-1" }),
    );
    // The form is emptied again after saving.
    await waitFor(() => expect(screen.getByLabelText("Key secret")).toHaveValue(""));
  });

  it("saving one card leaves what is not saved yet in the others alone (issue 1366)", async () => {
    stubApi();
    let now = HF;
    const saved = (change: Partial<Credential>) => {
      now = { ...now, ...change, updated_at: now.updated_at + 1 };
      return Promise.resolve(now);
    };
    vi.spyOn(api, "setCredentialValue").mockImplementation(() => saved({ value_set_at: 1 }));
    vi.spyOn(api, "setCredentialRules").mockImplementation(() => saved({ rules: [] }));
    vi.spyOn(api, "setCredentialPaused").mockImplementation(() => saved({ paused: true }));
    vi.spyOn(api, "setCredentialGrants").mockImplementation(() =>
      saved({ grants: [{ kind: "device", id: "dev_laptop" } as Credential["grants"][number]] }),
    );
    mount("/?credential=higgsfield-api");
    fireEvent.click(await screen.findByLabelText(/laptop/));
    const purpose = () => screen.getByLabelText("What it is for");
    fireEvent.change(purpose(), { target: { value: "Not saved yet" } });

    fireEvent.change(screen.getByLabelText("Key ID"), { target: { value: "id" } });
    fireEvent.change(screen.getByLabelText("Key secret"), { target: { value: "s" } });
    fireEvent.click(screen.getByRole("button", { name: "Replace value" }));
    await screen.findByText(/value saved/i);
    fireEvent.click(screen.getByRole("button", { name: /add rule/i }));
    await screen.findByText(/rules saved/i);
    fireEvent.click(screen.getByRole("switch", { name: /pause/i }));
    await waitFor(() => expect(screen.getByRole("switch", { name: /pause/i })).toBeChecked());
    expect(screen.getByLabelText(/laptop/)).toBeChecked();
    expect(purpose()).toHaveValue("Not saved yet");

    // Saving who may use it does not touch where it goes either.
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]!);
    await waitFor(() => expect(api.setCredentialGrants).toHaveBeenCalled());
    expect(purpose()).toHaveValue("Not saved yet");
  });

  it("grants a device", async () => {
    stubApi();
    const grant = vi
      .spyOn(api, "setCredentialGrants")
      .mockResolvedValue({ ...HF, grants: [{ kind: "device", id: "dev_laptop" }] });
    mount("/?credential=higgsfield-api");
    fireEvent.click(await screen.findByLabelText(/laptop/));
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    await waitFor(() =>
      expect(grant).toHaveBeenCalledWith("higgsfield-api", [{ kind: "device", id: "dev_laptop" }]),
    );
  });

  it("sends a key to the owner's own network only once switched on (#933)", async () => {
    stubApi();
    const update = vi
      .spyOn(api, "updateCredential")
      .mockResolvedValue({ ...HF, private_network: true });
    mount("/?credential=higgsfield-api");
    const toggle = await screen.findByRole("switch", { name: /runs on my own network/ });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    const where = toggle.closest(".settings-form") as HTMLElement;
    fireEvent.click(within(where).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(update).toHaveBeenCalledWith(
        "higgsfield-api",
        expect.objectContaining({ private_network: true }),
      ),
    );
  });

  it("asks for a backup password before the first credential", async () => {
    stubApi({ ...OVERVIEW, credentials: [], backup_password_set: false });
    mount();
    expect(await screen.findByText("Set a backup password first")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add a credential" })).toBeDisabled();
    expect(screen.getByRole("link", { name: "Set a backup password" })).toHaveAttribute(
      "href",
      "/settings/backups",
    );
  });

  it("creates a credential's shape from a preset, then opens it for its value", async () => {
    stubApi({ ...OVERVIEW, credentials: [] });
    const create = vi.spyOn(api, "createCredential").mockResolvedValue({ ...HF, has_value: false });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add a credential" }));
    fireEvent.click(screen.getByRole("radio", { name: "Higgsfield API" }));
    expect(screen.getByLabelText("Where it may be sent")).toHaveValue("api.higgsfield.ai");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "higgsfield-api",
          preset: "higgsfield",
          hosts: ["api.higgsfield.ai"],
        }),
      ),
    );
    expect(await screen.findByRole("button", { name: "Save value" })).toBeInTheDocument();
  });

  it("without dashboard sign-in: says why and offers to turn it on (SPEC-705 B1)", async () => {
    const refused = new ApiError("/api/credentials", 403, { detail: "only for a signed-in owner" });
    vi.spyOn(api, "credentials").mockRejectedValue(refused);
    vi.spyOn(api, "credentialJournal").mockRejectedValue(refused);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "mode").mockResolvedValue(LOCKED_MODE);
    vi.spyOn(api, "setupStatus").mockRejectedValue(new Error("not needed"));
    vi.spyOn(api, "ownerAccount").mockResolvedValue({ configured: true });
    const change = vi
      .spyOn(api, "changeMode")
      .mockResolvedValue({ ...LOCKED_MODE, dashboard_require_sign_in: true, restart_required: true, oauth_enabled: true });
    mount();
    const blocked = await screen.findByTestId("credentials-need-sign-in");
    expect(blocked).toHaveTextContent("Credentials need dashboard sign-in");
    expect(screen.queryByRole("button", { name: "Add a credential" })).not.toBeInTheDocument();
    const turnOn = await screen.findByRole("button", { name: "Turn on dashboard sign-in" });
    await waitFor(() => expect(turnOn).toBeEnabled());
    fireEvent.click(turnOn);
    await waitFor(() =>
      expect(change).toHaveBeenCalledWith(expect.objectContaining({ dashboard_require_sign_in: true })),
    );
    expect(await screen.findByText(/after the restart, sign in/i)).toBeInTheDocument();
  });

  it("without an owner account: offers to create it first", async () => {
    const refused = new ApiError("/api/credentials", 403, { detail: "only for a signed-in owner" });
    vi.spyOn(api, "credentials").mockRejectedValue(refused);
    vi.spyOn(api, "credentialJournal").mockRejectedValue(refused);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "mode").mockResolvedValue(LOCKED_MODE);
    vi.spyOn(api, "setupStatus").mockRejectedValue(new Error("not needed"));
    vi.spyOn(api, "ownerAccount").mockResolvedValue({ configured: false });
    mount();
    expect(await screen.findByRole("link", { name: "Create the owner account" })).toHaveAttribute(
      "href",
      "/onboarding?step=account",
    );
  });

  it("never sends back a grant to a device that signed out (SPEC-705 B4)", async () => {
    // The stored grants still name a device that is no longer signed in, and
    // an AI app connection the owner now takes away.
    stubApi({
      ...OVERVIEW,
      credentials: [
        {
          ...HF,
          grants: [
            { kind: "device", id: "dev_gone" },
            { kind: "profile", id: "claude" },
          ],
        },
      ],
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([
      {
        path: "claude",
        label: "Claude",
        vaults: [],
        stash: false,
        telegram: false,
        hidden_tools: [],
        semantic_routing: false,
        tool_count: 0,
        upstreams: [],
        managed: false,
      },
    ]);
    const grant = vi.spyOn(api, "setCredentialGrants").mockResolvedValue({ ...HF, grants: [] });
    mount("/?credential=higgsfield-api");
    fireEvent.click(await screen.findByLabelText("Claude"));
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    await waitFor(() => expect(grant).toHaveBeenCalledWith("higgsfield-api", []));
  });

  it("binds a connection grant to the connection as it is now (SPEC-705 B3)", async () => {
    // The stored grant was given to an earlier "claude" connection, since
    // deleted and created again: the new one is not shown as allowed, and
    // allowing it sends the generation this page shows.
    stubApi({
      ...OVERVIEW,
      credentials: [{ ...HF, grants: [{ kind: "profile", id: "claude", generation: "old" }] }],
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([
      {
        path: "claude",
        label: "Claude",
        vaults: [],
        stash: false,
        telegram: false,
        hidden_tools: [],
        semantic_routing: false,
        tool_count: 0,
        upstreams: [],
        managed: false,
        generation: "new",
      },
      {
        path: "default",
        label: null,
        vaults: [],
        stash: false,
        telegram: false,
        hidden_tools: [],
        semantic_routing: false,
        tool_count: 0,
        upstreams: [],
        managed: false,
      },
    ]);
    const grant = vi.spyOn(api, "setCredentialGrants").mockResolvedValue({ ...HF, grants: [] });
    mount("/?credential=higgsfield-api");
    const box = await screen.findByLabelText("Claude");
    expect(box).not.toBeChecked();
    // What "default" stands for is said beside it (#1400).
    expect(screen.getByLabelText(/^default · every AI app/)).toBeInTheDocument();
    fireEvent.click(box);
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    await waitFor(() =>
      expect(grant).toHaveBeenCalledWith("higgsfield-api", [
        { kind: "profile", id: "claude", generation: "new" },
      ]),
    );
  });

  it("lists grants to renew and opens the credential from there (issue 1058)", async () => {
    const profile = (path: string, generation: string | null) => ({
      path,
      label: path,
      vaults: [],
      stash: false,
      telegram: false,
      hidden_tools: [],
      semantic_routing: false,
      tool_count: 0,
      upstreams: [],
      managed: false,
      generation,
    });
    stubApi({
      ...OVERVIEW,
      credentials: [
        {
          ...HF,
          grants: [
            { kind: "profile", id: "claude", generation: null }, // saved before generations
            { kind: "profile", id: "codex", generation: "c1" }, // still the one granted
            { kind: "profile", id: "gone", generation: "g1" }, // deleted since
            { kind: "profile", id: "unknown", generation: "u1" }, // record damaged: not ours to fix
            { kind: "device", id: "dev_laptop" },
          ],
        },
      ],
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([
      profile("claude", "new"),
      profile("codex", "c1"),
      profile("unknown", null),
    ]);
    mount();
    const box = await screen.findByTestId("credentials-grant-again");
    const items = within(box)
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(items).toEqual(["higgsfield-api → claude", "higgsfield-api → gone"]);
    fireEvent.click(within(box).getAllByRole("link", { name: "higgsfield-api" })[0]);
    expect(await screen.findByLabelText("claude")).not.toBeChecked();
  });

  it("says nothing about grants to renew when every grant counts", async () => {
    stubApi({
      ...OVERVIEW,
      credentials: [{ ...HF, grants: [{ kind: "device", id: "dev_laptop" }] }],
    });
    mount();
    await screen.findAllByText("higgsfield-api");
    expect(screen.queryByTestId("credentials-grant-again")).toBeNull();
  });

  it("sets up a key that goes into the address as a query parameter (SPEC-705 B18)", async () => {
    stubApi({ ...OVERVIEW, credentials: [] });
    const create = vi.spyOn(api, "createCredential").mockResolvedValue({
      ...HF,
      name: "weather",
      preset: "query",
      headers: [],
      query_param: "appid",
      fields: [{ key: "key", label: "Key" }],
      has_value: false,
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add a credential" }));
    fireEvent.click(screen.getByRole("radio", { name: "Key in the URL" }));
    expect(screen.queryByLabelText("Header name")).not.toBeInTheDocument();
    const param = screen.getByLabelText("Query parameter name");
    expect(param).toHaveValue("api_key");
    fireEvent.change(param, { target: { value: "appid" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "weather" } });
    fireEvent.change(screen.getByLabelText("Where it may be sent"), {
      target: { value: "api.weather.example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ name: "weather", preset: "query", query_param: "appid" }),
      ),
    );
    // Its parameter stays editable on the credential itself.
    expect(await screen.findByLabelText("Query parameter name")).toHaveValue("appid");
  });
});
