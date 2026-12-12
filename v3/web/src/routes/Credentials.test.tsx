import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { Credential, CredentialsOverview } from "../lib/api/client";
import { api } from "../lib/api/client";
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
      editable_env: false,
      env: ["HF_KEY"],
    },
  ],
  devices: [{ id: "dev_laptop", name: "laptop", platform: "darwin-arm64" }],
  backup_password_set: true,
  backup_password_url: "/settings/backups",
  max_size_limit_mb: 1024,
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
});
