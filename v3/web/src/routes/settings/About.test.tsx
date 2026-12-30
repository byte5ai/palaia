import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { About } from "./About";

function mockInfoResponse(signIn: { method: string; provider_name: string | null }) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
    new Response(
      JSON.stringify({ version: "0.0.0", mode: "cloud", uptime_seconds: 1, sign_in: signIn }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    ),
  );
}

describe("Settings › About: sign-in (SPEC-204 deliverable #4)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows plain-language copy for an IdP-backed sign-in, no protocol jargon", async () => {
    mockInfoResponse({ method: "idp", provider_name: "GitHub" });
    render(
      <MemoryRouter>
        <About />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/sign in with github/i)).toBeInTheDocument();

    // The jargon rule (MASTERPLAN §5.5): no protocol acronym ever reaches
    // the person reading this page.
    const forbidden = ["oidc", "idp", "sso", "openid connect", "oauth"];
    const text = document.body.textContent?.toLowerCase() ?? "";
    for (const term of forbidden) {
      expect(text, `jargon leaked into settings copy: ${term}`).not.toContain(term);
    }
  });

  it("shows plain-language copy for a generic provider's display name", async () => {
    mockInfoResponse({ method: "idp", provider_name: "Example Workspace" });
    render(
      <MemoryRouter>
        <About />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/sign in with example workspace/i)).toBeInTheDocument();
  });

  it("shows the password door when no IdP is configured", async () => {
    mockInfoResponse({ method: "password", provider_name: null });
    render(
      <MemoryRouter>
        <About />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/sign in with a password/i)).toBeInTheDocument();
  });

  it("is honest when nothing is configured yet", async () => {
    mockInfoResponse({ method: "none", provider_name: null });
    render(
      <MemoryRouter>
        <About />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/no sign-in configured/i)).toBeInTheDocument();
  });

  it("says when an account exists that the dashboard doesn't ask for, with the way to the switch (issue 1364)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) =>
      new Response(
        JSON.stringify(
          String(input).includes("/api/auth/owner")
            ? { configured: true }
            : {
                version: "0.0.0",
                mode: "locked",
                uptime_seconds: 1,
                sign_in: { method: "none", provider_name: null, required: false },
              },
        ),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    render(
      <MemoryRouter>
        <About />
      </MemoryRouter>,
    );

    const row = await screen.findByRole("link", { name: /doesn't ask for it/i });
    expect(row).toHaveAttribute("href", "/settings/access");
    expect(screen.queryByText(/no owner account can sign in yet/i)).not.toBeInTheDocument();
  });
});
