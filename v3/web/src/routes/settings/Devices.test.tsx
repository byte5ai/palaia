import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type { DeviceSignIn, DevicesView } from "../../lib/api/client";
import { DeviceConfirm, Devices } from "./Devices";

const NOW = Math.floor(Date.now() / 1000);

const PENDING: DeviceSignIn = {
  user_code: "BCDF-GHJK",
  name: "build server",
  platform: "linux-amd64",
  requested_at: NOW - 30,
  expires_at: NOW + 570,
  state: "pending",
};

function view(overrides: Partial<DevicesView> = {}): DevicesView {
  return {
    devices: [
      {
        id: "dev_1",
        name: "work laptop",
        platform: "darwin-arm64",
        signed_in_at: NOW - 86400,
        last_used_at: null,
      },
    ],
    pending: [],
    add: {
      hub_url: "http://palaia.local:8420",
      unix: "curl -fsSL 'http://palaia.local:8420/gateway/v1/install.sh' | sh",
      windows: "irm 'http://palaia.local:8420/gateway/v1/install.ps1' | iex",
    },
    ...overrides,
  };
}

type Call = { method: string; path: string };

/** Answers by `METHOD path`; records every call. */
function mockHub(routes: Record<string, () => Response>): Call[] {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    calls.push({ method, path: url.pathname });
    const route = routes[`${method} ${url.pathname}`];
    if (!route) return json({ detail: "not mocked" }, 500);
    return route();
  });
  return calls;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderAt(path: string) {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/settings/devices" element={<Devices />} />
          <Route path="/devices/confirm" element={<DeviceConfirm />} />
        </Routes>
      </MemoryRouter>
    </ToastProvider>,
  );
}

/** docs/design/system.md §3 rule 0: no protocol or implementation word in
 * what the person reads. The pasted lines are commands, not copy. */
function expectPlainCopy() {
  const clone = document.body.cloneNode(true) as HTMLElement;
  clone.querySelectorAll("code").forEach((node) => node.remove());
  const text = clone.textContent ?? "";
  for (const term of [
    /\bapi\b/i,
    /\bjson\b/i,
    /\brfc\b/i,
    /\boauth\b/i,
    /\btoken\b/i,
    /\bkey\b/i,
    /\bhttp\b/i,
  ]) {
    expect(text, `jargon in the Devices copy: ${term}`).not.toMatch(term);
  }
}

describe("Settings › Devices (SPEC-705)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists signed-in devices and shows exactly one line per system", async () => {
    mockHub({ "GET /api/devices": () => json(view()) });
    renderAt("/settings/devices");

    expect(await screen.findByText("work laptop")).toBeInTheDocument();
    expect(screen.getByText("macOS · ARM")).toBeInTheDocument();
    expect(screen.getByText("Not used yet")).toBeInTheDocument();
    const lines = Array.from(document.querySelectorAll("code")).map(
      (node) => node.textContent,
    );
    expect(lines).toEqual([
      "curl -fsSL 'http://palaia.local:8420/gateway/v1/install.sh' | sh",
      "irm 'http://palaia.local:8420/gateway/v1/install.ps1' | iex",
    ]);
    expect(
      screen.getByRole("button", { name: /copy this line: mac and linux/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /copy this line: windows/i }),
    ).toBeInTheDocument();
    expectPlainCopy();
  });

  it("says so when no device is signed in", async () => {
    mockHub({ "GET /api/devices": () => json(view({ devices: [] })) });
    renderAt("/settings/devices");
    expect(await screen.findByText(/no devices yet/i)).toBeInTheDocument();
  });

  it("approves a waiting sign-in from the screen itself", async () => {
    let approved = false;
    const calls = mockHub({
      "GET /api/devices": () =>
        json(view({ pending: approved ? [] : [PENDING] })),
      "POST /api/devices/sign-ins/BCDF-GHJK/approve": () => {
        approved = true;
        return json({ ...PENDING, state: "approved" });
      },
    });
    renderAt("/settings/devices");

    expect(await screen.findByText("build server")).toBeInTheDocument();
    expect(screen.getByText(/Code BCDF-GHJK/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));

    expect(
      await screen.findByText(/build server is approved/i),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "POST",
      path: "/api/devices/sign-ins/BCDF-GHJK/approve",
    });
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Approve" })).toBeNull(),
    );
  });

  it("denies a waiting sign-in", async () => {
    const calls = mockHub({
      "GET /api/devices": () => json(view({ pending: [PENDING] })),
      "POST /api/devices/sign-ins/BCDF-GHJK/deny": () =>
        json({ ...PENDING, state: "denied" }),
    });
    renderAt("/settings/devices");
    fireEvent.click(await screen.findByRole("button", { name: "Deny" }));
    expect(
      await screen.findByText(/build server was denied/i),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "POST",
      path: "/api/devices/sign-ins/BCDF-GHJK/deny",
    });
  });

  it("signs a device out after saying what that means", async () => {
    let gone = false;
    const calls = mockHub({
      "GET /api/devices": () => json(view(gone ? { devices: [] } : {})),
      "DELETE /api/devices/dev_1": () => {
        gone = true;
        return new Response(null, { status: 204 });
      },
    });
    renderAt("/settings/devices");

    fireEvent.click(
      await screen.findByRole("button", { name: "Sign out: work laptop" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText(/can no longer use your credentials/i),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Sign out device" }),
    );

    expect(
      await screen.findByText(/work laptop is signed out/i),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "DELETE",
      path: "/api/devices/dev_1",
    });
    expect(await screen.findByText(/no devices yet/i)).toBeInTheDocument();
  });

  it("without dashboard sign-in: says why and offers to turn it on (SPEC-705 B1)", async () => {
    mockHub({
      "GET /api/devices": () => json({ detail: "only for a signed-in owner" }, 403),
      "GET /api/mode": () =>
        json({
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
        }),
      "GET /api/auth/owner": () => json({ configured: true }),
    });
    renderAt("/settings/devices");
    const blocked = await screen.findByTestId("devices-need-sign-in");
    expect(blocked).toHaveTextContent("Devices need dashboard sign-in");
    expect(
      await screen.findByRole("button", { name: "Turn on dashboard sign-in" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Add a device")).not.toBeInTheDocument();
  });

  it("offers a retry when the hub does not answer", async () => {
    mockHub({ "GET /api/devices": () => json({ detail: "down" }, 503) });
    renderAt("/settings/devices");
    expect(
      await screen.findByText(/couldn't load your devices/i),
    ).toBeInTheDocument();
  });
});

describe("The page a device's sign-in link opens (SPEC-705)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows who asks, with name, system, time and code, and approves", async () => {
    const calls = mockHub({
      "GET /api/devices/sign-ins/BCDF-GHJK": () => json(PENDING),
      "POST /api/devices/sign-ins/BCDF-GHJK/approve": () =>
        json({ ...PENDING, state: "approved" }),
    });
    renderAt("/devices/confirm?code=BCDF-GHJK");

    expect(
      await screen.findByText("build server wants to sign in"),
    ).toBeInTheDocument();
    expect(screen.getByText("Linux · Intel or AMD")).toBeInTheDocument();
    expect(screen.getByText("BCDF-GHJK")).toBeInTheDocument();
    expect(screen.getByText("Asked at")).toBeInTheDocument();
    expectPlainCopy();

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(
      await screen.findByText(/approved\. the computer finishes signing in/i),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "POST",
      path: "/api/devices/sign-ins/BCDF-GHJK/approve",
    });
  });

  it("denies", async () => {
    const calls = mockHub({
      "GET /api/devices/sign-ins/BCDF-GHJK": () => json(PENDING),
      "POST /api/devices/sign-ins/BCDF-GHJK/deny": () =>
        json({ ...PENDING, state: "denied" }),
    });
    renderAt("/devices/confirm?code=BCDF-GHJK");
    fireEvent.click(await screen.findByRole("button", { name: "Deny" }));
    expect(
      await screen.findByText(/denied\. the computer is not signed in/i),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "POST",
      path: "/api/devices/sign-ins/BCDF-GHJK/deny",
    });
  });

  it("says plainly when the code has expired, and takes a typed one", async () => {
    mockHub({
      "GET /api/devices/sign-ins/OLDC-ODES": () =>
        json({ detail: "gone" }, 404),
      "GET /api/devices/sign-ins/BCDF-GHJK": () => json(PENDING),
    });
    renderAt("/devices/confirm?code=OLDC-ODES");

    expect(
      await screen.findByText("No sign-in with this code"),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/code shown on the computer/i), {
      target: { value: "BCDF-GHJK" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(
      await screen.findByText("build server wants to sign in"),
    ).toBeInTheDocument();
  });

  it("asks for dashboard sign-in instead of approving without it (SPEC-705 B1)", async () => {
    const calls = mockHub({
      "GET /api/devices/sign-ins/BCDF-GHJK": () =>
        json({ detail: "only for a signed-in owner" }, 403),
      "GET /api/auth/owner": () => json({ configured: false }),
    });
    renderAt("/devices/confirm?code=BCDF-GHJK");
    const blocked = await screen.findByTestId("devices-need-sign-in");
    expect(blocked).toHaveTextContent("Devices need dashboard sign-in");
    expect(
      await screen.findByRole("link", { name: "Create the owner account" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  it("asks for the code when the link carries none", async () => {
    const calls = mockHub({});
    renderAt("/devices/confirm");
    expect(
      await screen.findByLabelText(/code shown on the computer/i),
    ).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("offers no buttons for a sign-in that was already answered", async () => {
    mockHub({
      "GET /api/devices/sign-ins/BCDF-GHJK": () =>
        json({ ...PENDING, state: "denied" }),
    });
    renderAt("/devices/confirm?code=BCDF-GHJK");
    expect(await screen.findByText(/already answered/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
