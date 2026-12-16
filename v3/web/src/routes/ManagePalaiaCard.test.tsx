import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { SignedInApp, TokenInfo } from "../lib/api/client";
import { api } from "../lib/api/client";
import { ManagePalaiaCard } from "./ManagePalaiaCard";
import { connectionsOf } from "./manageConnections";

const KEY: TokenInfo = {
  id: "k1",
  name: "Codex",
  profile: "default",
  scopes: ["vault:work:read"],
  created_at: "2026-01-01T00:00:00Z",
  revoked_at: null,
  last_used_at: null,
};
const ADMIN_KEY: TokenInfo = { ...KEY, id: "k2", name: "Ops", scopes: ["hub:admin"] };
const REVOKED: TokenInfo = { ...KEY, id: "k3", name: "Old", revoked_at: "2026-01-02T00:00:00Z" };
const APP: SignedInApp = {
  client_id: "https://claude.test/client.json",
  client_name: "Claude Code",
  profile: "default",
  signed_in_at: "2026-01-01T00:00:00Z",
  manages_palaia: true,
};

function mount(tokens: TokenInfo[], signIns: SignedInApp[], onToken = vi.fn(), onSignIn = vi.fn()) {
  render(
    <ToastProvider>
      <ManagePalaiaCard connections={connectionsOf(tokens, signIns, onToken, onSignIn)} />
    </ToastProvider>,
  );
  return { onToken, onSignIn };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("AI apps › Manage palaia (SPEC-703)", () => {
  it("lists live connections and which ones may manage palaia", () => {
    mount([KEY, ADMIN_KEY, REVOKED], [APP]);
    expect(screen.getByRole("button", { name: "Allow: Codex" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Take back: Ops" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Take back: Claude Code" })).toBeInTheDocument();
    expect(screen.queryByText("Old")).not.toBeInTheDocument();
  });

  // Issue 589: every connection says when it last made a request — a
  // signed-in app (by the name it registered) as well as an access key.
  it("shows each connection's last request", () => {
    const minutesAgo = (n: number) => new Date(Date.now() - n * 60_000).toISOString();
    mount(
      [{ ...KEY, last_used_at: minutesAgo(5) }],
      [{ ...APP, client_name: "Claude", last_used_at: minutesAgo(2) }, { ...APP, client_id: "x", client_name: "ChatGPT" }],
    );
    expect(screen.getByRole("columnheader", { name: "Last request" })).toBeInTheDocument();
    const cells = (name: string) => screen.getByRole("rowheader", { name: new RegExp(`^${name}`) }).closest("tr")!;
    expect(cells("Codex")).toHaveTextContent("5 min ago");
    expect(cells("Claude")).toHaveTextContent("2 min ago");
    expect(cells("ChatGPT")).toHaveTextContent("No request yet");
  });

  it("asks before allowing, then grants it", async () => {
    const grant = vi.spyOn(api, "setTokenManagesPalaia").mockResolvedValue({
      ...KEY,
      scopes: [...KEY.scopes, "hub:admin"],
    });
    const { onToken } = mount([KEY], []);
    fireEvent.click(screen.getByRole("button", { name: "Allow: Codex" }));
    expect(grant).not.toHaveBeenCalled();
    expect(await screen.findByText(/let codex manage palaia\?/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(grant).toHaveBeenCalledWith("k1", true));
    expect(onToken).toHaveBeenCalled();
  });

  it("takes it back from a signed-in app at once", async () => {
    const take = vi
      .spyOn(api, "setSignInManagesPalaia")
      .mockResolvedValue({ sign_ins: 1, allowed: false });
    const { onSignIn } = mount([], [APP]);
    fireEvent.click(screen.getByRole("button", { name: "Take back: Claude Code" }));
    await waitFor(() => expect(take).toHaveBeenCalledWith(APP.client_id, "default", false));
    expect(onSignIn).toHaveBeenCalledWith({ ...APP, manages_palaia: false });
  });
});
