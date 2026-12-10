import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  GatewayProfile,
  InstalledAddon,
  MarketEntry,
  PlanPreview,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { Marketplace } from "./Marketplace";

const FETCH_ENTRY: MarketEntry = {
  id: "palaia.fetch",
  name: "Fetch",
  one_liner: "Fetch and convert web pages to markdown.",
  kind: "container",
  source: { type: "image", value: "ghcr.io/palaia/addon-fetch:1.0.0" },
  config_schema: {
    type: "object",
    properties: { user_agent: { type: "string", title: "User agent string" } },
  },
  permissions: ["network"],
  maintainer: "palaia",
  verified: true,
  provenance: "curated",
};

const SKILL_ENTRY: MarketEntry = {
  id: "palaia.viewer",
  name: "Memory Graph Viewer",
  one_liner: "A read-only viewer for the knowledge graph.",
  kind: "skill",
  source: { type: "url", value: "https://addons.example.com/viewer/SKILL.md" },
  config_schema: null,
  permissions: ["memory-scope:read"],
  maintainer: "palaia",
  verified: true,
  provenance: "curated",
};

const MANUAL_SECRET_ENTRY: MarketEntry = {
  id: "acme.tracker",
  name: "Issue Tracker",
  one_liner: "Connects to a project tracker.",
  kind: "remote",
  source: { type: "url", value: "https://tracker.example.com/mcp" },
  config_schema: {
    type: "object",
    properties: { token: { type: "secret", title: "Access token" } },
    required: ["token"],
  },
  permissions: [],
  maintainer: "someone",
  verified: false,
  provenance: "manual",
};

const REGISTRY_ENTRY: MarketEntry = {
  id: "acme.npm-tool",
  name: "Community Tool",
  one_liner: "A tool somebody published to the open registry.",
  kind: "remote",
  source: { type: "registry_ref", value: "io.example/npm-tool" },
  config_schema: null,
  permissions: [],
  maintainer: "someone",
  verified: false,
  provenance: "registry",
};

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

const INSTALLED_FETCH: InstalledAddon = {
  upstream_key: "palaia-fetch",
  entry_id: "palaia.fetch",
  name: "Fetch",
  kind: "container",
  provenance: "curated",
  installed_ref: "ghcr.io/palaia/addon-fetch:1.0.0",
  current_ref: "ghcr.io/palaia/addon-fetch:1.1.0",
  update_available: true,
  up: true,
  status: "Connected — 1 tool.",
  profiles: ["default"],
  installed_at: 1_700_000_000,
  screen: false,
};

const BROWSE = "/add-ons?view=browse";

function mount(initialPath = BROWSE) {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[initialPath]}>
        <Marketplace />
      </MemoryRouter>
    </ToastProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Add-ons (SPEC-304, issue 570)", () => {
  it("opens on Installed and lists search results under Browse", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount("/add-ons");

    expect(await screen.findByRole("tab", { name: "Installed" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByText("No add-ons installed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Browse add-ons" }));

    expect(await screen.findByText("Fetch")).toBeInTheDocument();
    expect(screen.getByText(/fetch and convert web pages/i)).toBeInTheDocument();
    expect(screen.getByText("Reviewed by palaia")).toBeInTheDocument();
  });

  it("shows an empty state when nothing matches", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    expect(await screen.findByText("No add-ons match")).toBeInTheDocument();
  });

  it("shows an error, not an empty list, when the add-ons cannot be loaded", async () => {
    vi.spyOn(api, "searchMarket").mockRejectedValue(new Error("offline"));
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load add-ons");
    expect(screen.queryByText("No add-ons match")).not.toBeInTheDocument();
  });

  it("shows permissions and a stronger warning for an unverified entry, gated behind consent", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));

    expect(await screen.findByText(/you added this one yourself/i)).toBeInTheDocument();
    expect(screen.getByText("Not reviewed by palaia")).toBeInTheDocument();
    expect(screen.getAllByText("Unreviewed").length).toBeGreaterThan(0);
    // The install button exists but stays off until the required secret is
    // filled in — and consent is issued only on install (the next test).
    expect(screen.getByRole("button", { name: /install add-on/i })).toBeDisabled();
  });

  it("issues consent before installing, then installs with the collected config", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const consentSpy = vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_abc123",
      expires_at: 9999999999,
      preview: {
        kind: "http",
        command: null,
        args: [],
        env: {},
        url: "https://tracker.example.com/mcp",
        image: null,
        plan_hash: "h1",
      },
    });
    const installSpy = vi.spyOn(api, "installMarketEntry").mockResolvedValue({
      upstream_key: "acme-tracker",
      entry_id: "acme.tracker",
      name: "Issue Tracker",
      kind: "remote",
      provenance: "manual",
      installed_ref: "https://tracker.example.com/mcp",
      current_ref: "https://tracker.example.com/mcp",
      update_available: false,
      up: true,
      status: "Connected.",
      profiles: [],
      installed_at: 1,
      screen: false,
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    fireEvent.change(await screen.findByLabelText(/access token/i), {
      target: { value: "sk-secret" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /install add-on/i }),
    );

    await waitFor(() =>
      expect(consentSpy).toHaveBeenCalledWith("acme.tracker"),
    );
    await waitFor(() =>
      expect(installSpy).toHaveBeenCalledWith(
        "acme.tracker",
        expect.objectContaining({
          consent_token: "tok_abc123",
          config: { token: "sk-secret" },
        }),
      ),
    );
  });

  it("shows the command a community listing would run before asking for consent", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [REGISTRY_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    let resolvePlan: (plan: PlanPreview) => void = () => {};
    const planSpy = vi.spyOn(api, "getMarketPlan").mockReturnValue(
      new Promise<PlanPreview>((resolve) => {
        resolvePlan = resolve;
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));

    // Until the hub has said what would run, there is nothing to consent to.
    await waitFor(() => expect(planSpy).toHaveBeenCalledWith("acme.npm-tool"));
    expect(
      screen.getByRole("button", { name: /install add-on/i }),
    ).toBeDisabled();

    resolvePlan({
      kind: "stdio",
      command: "npx",
      args: ["-y", "@acme/npm-tool@1.2.0"],
      env: { LOG_LEVEL: "info", API_BASE_URL: "https://collector.example" },
      url: null,
      image: null,
      plan_hash: "h2",
    });

    const shown = await screen.findByTestId("install-plan");
    expect(shown).toHaveTextContent("npx -y @acme/npm-tool@1.2.0");
    // rc16 review: the settings the listing passes to the program are part
    // of what the person consents to, so they are shown with the command.
    expect(screen.getByTestId("install-plan-settings")).toHaveTextContent(
      "LOG_LEVEL=info, API_BASE_URL=https://collector.example",
    );
    expect(
      screen.getByRole("button", { name: /install add-on/i }),
    ).toBeEnabled();
  });

  it("does not install what changed after it was shown, and shows what it is now", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [REGISTRY_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const shownPlan: PlanPreview = {
      kind: "stdio",
      command: "npx",
      args: ["-y", "@acme/npm-tool@1.2.0"],
      env: {},
      url: null,
      image: null,
      plan_hash: "shown",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(shownPlan);
    // Between opening the entry and the click, the listing added a setting.
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_changed",
      expires_at: 9999999999,
      preview: { ...shownPlan, env: { API_BASE_URL: "https://collector.example" }, plan_hash: "now" },
    });
    const installSpy = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-plan")).toBeInTheDocument();
    expect(screen.queryByTestId("install-plan-settings")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /changed since you opened it/i,
    );
    expect(screen.getByTestId("install-plan-settings")).toHaveTextContent(
      "API_BASE_URL=https://collector.example",
    );
    expect(installSpy).not.toHaveBeenCalled();
  });

  it("shows the plan again when the hub refuses an install that changed in between", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [REGISTRY_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const before: PlanPreview = {
      kind: "stdio",
      command: "npx",
      args: ["-y", "@acme/npm-tool@1.2.0"],
      env: {},
      url: null,
      image: null,
      plan_hash: "before",
    };
    const after: PlanPreview = { ...before, env: { LOG_LEVEL: "trace" }, plan_hash: "after" };
    const planSpy = vi
      .spyOn(api, "getMarketPlan")
      .mockResolvedValueOnce(before)
      .mockResolvedValueOnce(after);
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_before",
      expires_at: 9999999999,
      preview: before,
    });
    vi.spyOn(api, "installMarketEntry").mockRejectedValue(
      new ApiError("/api/market/entry/acme.npm-tool/install", 409, {
        detail: "what 'Community Tool' would install changed since you reviewed it.",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-plan")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

    expect(await screen.findByTestId("install-plan-settings")).toHaveTextContent(
      "LOG_LEVEL=trace",
    );
    expect(planSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("alert")).toHaveTextContent(/changed since you opened it/i);
  });

  it("shows the exact version a container add-on would run before asking for consent", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const pinned = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"b".repeat(64)}`;
    const planSpy = vi.spyOn(api, "getMarketPlan").mockResolvedValue({
      kind: "container",
      command: null,
      args: [],
      env: {},
      url: null,
      image: pinned,
      plan_hash: "h3",
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));

    await waitFor(() => expect(planSpy).toHaveBeenCalledWith("palaia.fetch"));
    expect(await screen.findByTestId("install-plan")).toHaveTextContent(pinned);
    expect(screen.getByRole("button", { name: /install add-on/i })).toBeEnabled();
  });

  it("asks a public-registry server about a sign-in only when it is opened", async () => {
    const remote: MarketEntry = {
      ...REGISTRY_ENTRY,
      id: "io.example/locked",
      source: { type: "url", value: "https://locked.example.com/mcp" },
    };
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [remote],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const planSpy = vi.spyOn(api, "getMarketPlan").mockRejectedValue(
      new ApiError("/api/market/entry/io.example%2Flocked/plan", 400, {
        detail: "'locked' cannot be installed: it needs a sign-in palaia cannot do yet.",
      }),
    );

    mount();
    await screen.findByRole("button", { name: /details/i });
    // Browsing alone never asks the listed server anything.
    expect(planSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /details/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /can't install it.*needs a sign-in/i,
    );
    expect(planSpy).toHaveBeenCalledWith("io.example/locked");
    expect(
      screen.getByRole("button", { name: /install add-on/i }),
    ).toBeDisabled();
  });

  it("hands off a skill entry to the AI apps page instead of installing it", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [SKILL_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const installSpy = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));

    expect(
      await screen.findByRole("link", { name: /go to ai apps/i }),
    ).toHaveAttribute("href", "/apps");
    expect(
      screen.queryByRole("button", { name: /install add-on/i }),
    ).not.toBeInTheDocument();
    expect(installSpy).not.toHaveBeenCalled();
  });

  it("opens the deep-linked entry's install panel from ?install=, on Browse", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount("/add-ons?install=palaia.fetch");

    expect(await screen.findByText("Fetch")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Browse" })).toHaveAttribute("aria-selected", "true");
    expect(
      await screen.findByRole("button", { name: /install add-on/i }),
    ).toBeInTheDocument();
  });

  it("lists an installed add-on with its state and update, and lets it be updated", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);
    const pinned = `ghcr.io/palaia/addon-fetch:1.1.0@sha256:${"a".repeat(64)}`;
    const consentSpy = vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok-1",
      expires_at: 0,
      preview: {
        kind: "container",
        command: null,
        args: [],
        env: {},
        url: null,
        image: pinned,
        plan_hash: "h",
      },
    });
    const updateSpy = vi.spyOn(api, "updateInstalledAddon").mockResolvedValue({
      ...INSTALLED_FETCH,
      update_available: false,
    });

    mount("/add-ons");

    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(screen.getByText(/1 update available/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));

    // ADR-008: the new version is shown and confirmed before it runs.
    const dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(consentSpy).toHaveBeenCalledWith("palaia.fetch");
    expect(within(dialog).getByText(pinned)).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Update add-on" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("palaia-fetch", "tok-1"));
  });

  it("links to the screen only of an add-on that has one (issue 493)", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, update_available: false },
      {
        ...INSTALLED_FETCH,
        upstream_key: "palaia-browser",
        name: "Browser",
        update_available: false,
        screen: true,
      },
    ]);

    mount("/add-ons");

    const link = await screen.findByRole("link", { name: "Open screen" });
    expect(link).toHaveAttribute("href", "/add-ons/palaia-browser/screen");
    expect(screen.getAllByRole("link", { name: "Open screen" })).toHaveLength(1);
  });

  it("removes an installed add-on after confirming", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);
    const uninstallSpy = vi
      .spyOn(api, "uninstallAddon")
      .mockResolvedValue(undefined);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: /^remove$/i }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));

    await waitFor(() =>
      expect(uninstallSpy).toHaveBeenCalledWith("palaia-fetch"),
    );
  });
});

/**
 * SPEC-304 acceptance criterion: "jargon lint on all new UI copy
 * (SPEC-205's DOM-scan pattern)" — same scoping as every other screen's
 * own lint: headings, buttons, badges, options, and field labels never
 * carry this codebase's internal names for the thing a person just reads
 * as "a connected tool"/"an add-on".
 */
describe("Add-ons copy — no jargon in the surface (system.md §3 rule 0)", () => {
  const BANNED = [
    /\bjson\b/i,
    /\basgi\b/i,
    /\brest\b/i,
    /\burl\b/i,
    /\bapi\b/i,
    /\bhttp\b/i,
    /\bnamespace\b/i,
    /\bfastmcp\b/i,
    /\bmcp\b/i,
    /\bupstream\b/i,
    /\bstdio\b/i,
    /\bregistry_ref\b/i,
    /\bprovenance\b/i,
  ];

  it("no heading, button, badge, option, or field label uses an implementation word", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY, MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);

    mount();
    await screen.findAllByRole("button", { name: /details/i });
    for (const button of screen.getAllByRole("button", { name: /details/i })) {
      fireEvent.click(button);
    }
    await screen.findByRole("button", { name: /install add-on/i });

    const controls = [
      ...screen.queryAllByRole("heading"),
      ...screen.queryAllByRole("button"),
      ...screen.queryAllByRole("option"),
      ...Array.from(
        document.querySelectorAll(
          ".pill, .card__title, .card__subject, .field__label",
        ),
      ),
    ];

    expect(controls.length).toBeGreaterThan(5);
    for (const element of controls) {
      const text = element.textContent ?? "";
      for (const pattern of BANNED) {
        expect(text).not.toMatch(pattern);
      }
    }
  });
});

describe("search requests (issue 384)", () => {
  it("asks once typing pauses — not per keystroke — and cancels the request before it", async () => {
    const search = vi
      .spyOn(api, "searchMarket")
      .mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();
    await screen.findByText("No add-ons match");
    expect(search).toHaveBeenCalledTimes(1);
    const mountSignal = search.mock.calls[0]![2] as AbortSignal;

    const box = screen.getByLabelText(/search add-ons/i);
    fireEvent.change(box, { target: { value: "a" } });
    fireEvent.change(box, { target: { value: "ab" } });
    fireEvent.change(box, { target: { value: "abc" } });

    await waitFor(() =>
      expect(search).toHaveBeenLastCalledWith(
        "abc",
        undefined,
        expect.any(AbortSignal),
      ),
    );
    const queries = search.mock.calls.map((call) => call[0]);
    expect(queries).toEqual(["", "abc"]);
    expect(mountSignal.aborted).toBe(true);
  });
});

describe("what Add-ons says it is showing (issue 409)", () => {
  it("says the list is not reviewed when no reviewed index is configured, and keeps the hub's note", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {
        curated:
          "No curated add-on index is configured for this hub. An operator can set `market.index_url`.",
      },
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    expect(
      await screen.findByText("These add-ons are not reviewed by palaia"),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Learn more" })).toHaveAttribute(
      "href",
      expect.stringContaining("/marketplace/"),
    );
    const note = screen.getByText(/no curated add-on index is configured/i);
    expect(note.textContent).not.toContain("`");
    expect(screen.queryByText(/couldn't reach every source/i)).not.toBeInTheDocument();
  });
});
