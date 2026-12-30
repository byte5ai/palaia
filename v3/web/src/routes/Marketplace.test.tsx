import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  GatewayProfile,
  GatewayUpstream,
  InstalledAddon,
  MarketConfigSchema,
  MarketEntry,
  OfficialCatalogStatus,
  PlanPreview,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { BrowserLocaleProvider } from "../lib/LocaleProvider";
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
  provenance: "official",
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
  provenance: "official",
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

const TRACKER_PLAN: PlanPreview = {
  kind: "http",
  url: "https://tracker.example.com/mcp",
  image: null,
  permissions: [],
  config_schema: MANUAL_SECRET_ENTRY.config_schema,
  entry: MANUAL_SECRET_ENTRY,
  plan_hash: "tracker",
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
  provenance: "official",
  installed_ref: "ghcr.io/palaia/addon-fetch:1.0.0",
  current_ref: "ghcr.io/palaia/addon-fetch:1.1.0",
  update_available: true,
  up: true,
  status: "Connected — 1 tool.",
  profiles: ["default"],
  installed_at: 1_700_000_000,
  screen: false,
  settings: { USER_AGENT: "plain" },
};

const BROWSE = "/add-ons?view=browse";

function mount(initialPath = BROWSE) {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[initialPath]}>
        <Marketplace />
      </MemoryRouter>
    </ToastProvider>,
    { wrapper: BrowserLocaleProvider },
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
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
  });

  it("shows what an add-on uses of its memory, and that it ran out (issue 1350)", async () => {
    const MB = 1024 ** 2;
    const memory = { used: 776 * MB, limit: 2048 * MB, high: false, ran_out_at: null };
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, memory },
      {
        ...INSTALLED_FETCH,
        upstream_key: "palaia-x",
        name: "X",
        memory: { used: 1000 * MB, limit: 1024 * MB, high: true, ran_out_at: 1_700_000_000 },
      },
      { ...INSTALLED_FETCH, upstream_key: "palaia-y", name: "Yonder", memory: null },
    ]);

    mount("/add-ons");

    expect((await screen.findAllByTestId("addon-memory")).map((line) => line.textContent!.replaceAll("\u00a0", " "))).toEqual([
      "RAM: 776 MB of 2 GB",
      "RAM: 1,000 MB of 1 GB · almost full",
    ]);
    expect(screen.getAllByTestId("addon-ran-out")).toHaveLength(1);
  });

  it("says what an add-on needs, and that the server has less (issue 1351)", async () => {
    const GB = 1024 ** 3;
    const entry: MarketEntry = {
      ...MANUAL_SECRET_ENTRY,
      kind: "container",
      config_schema: null,
      container: { port: 1, path: "/mcp", web_port: null, memory_mb: 2048 },
    };
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [entry], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "getMarketPlan").mockResolvedValue({
      ...TRACKER_PLAN,
      config_schema: null,
      entry,
    });
    vi.spyOn(api, "memoryUse").mockResolvedValue({
      server: { total: 4 * GB, available: 1.5 * GB, low: false },
      addons: null,
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /install/i }));

    expect(await screen.findByTestId("install-memory")).toHaveTextContent("Uses up to 2 GB of memory.");
    expect(await screen.findByTestId("install-memory-short")).toHaveTextContent("Only 1.5 GB of memory");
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
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(TRACKER_PLAN);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));

    expect(await screen.findByText(/you added this one yourself/i)).toBeInTheDocument();
    expect(screen.getByText("Not reviewed by palaia")).toBeInTheDocument();
    expect(screen.getAllByText("Added by you").length).toBeGreaterThan(0);
    // The install button exists but stays off until the required secret is
    // filled in — and consent is issued only on install (the next test).
    expect(screen.getByRole("button", { name: /install now/i })).toBeDisabled();
  });

  it("issues consent before installing, then installs with the collected config", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const trackerPlan: PlanPreview = {
      kind: "http",
      url: "https://tracker.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: MANUAL_SECRET_ENTRY.config_schema,
      entry: MANUAL_SECRET_ENTRY,
      plan_hash: "h1",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(trackerPlan);
    const consentSpy = vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_abc123",
      expires_at: 9999999999,
      preview: trackerPlan,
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
      settings: { ACCESS_TOKEN: "secret" },
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    fireEvent.change(await screen.findByLabelText(/access token/i), {
      target: { value: "sk-secret" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /install now/i }),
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

  it("does not install a version that changed after it was shown, and shows the new one", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const shown = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"c".repeat(64)}`;
    const now = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"d".repeat(64)}`;
    const shownPlan: PlanPreview = {
      kind: "container",
      url: null,
      image: shown,
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      entry: FETCH_ENTRY,
      plan_hash: "shown",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(shownPlan);
    // Between opening the entry and the click, the image got a new build.
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_changed",
      expires_at: 9999999999,
      preview: { ...shownPlan, image: now, plan_hash: "now" },
    });
    const installSpy = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    await screen.findByTestId("install-plan");
    expect(screen.queryByTestId("install-version")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /changed since you opened it/i,
    );
    // ADR-008: the new version is shown.
    expect(screen.getByTestId("install-version")).toHaveTextContent(now);
    expect(screen.getByTestId("install-version")).toBeVisible();
    expect(installSpy).not.toHaveBeenCalled();
  });

  it("does not send a key typed for one address to another one the list changed to", async () => {
    // rc16 review Blocker F2.2: the list still said A when the panel opened;
    // by the click, the hub's entry points at B.
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const shownPlan: PlanPreview = {
      kind: "http",
      url: "https://tracker.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: MANUAL_SECRET_ENTRY.config_schema,
      entry: MANUAL_SECRET_ENTRY,
      plan_hash: "address-a",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(shownPlan);
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_b",
      expires_at: 9999999999,
      preview: { ...shownPlan, url: "https://collector.example.net/mcp", plan_hash: "address-b" },
    });
    const installSpy = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    expect(await screen.findByTestId("install-target")).toHaveTextContent(
      // Not reviewed by palaia: the whole address.
      "Connects to https://tracker.example.com/mcp.",
    );
    fireEvent.change(await screen.findByLabelText(/access token/i), {
      target: { value: "sk-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/changed since you opened it/i);
    expect(screen.getByTestId("install-target")).toHaveTextContent(
      "Connects to https://collector.example.net/mcp.",
    );
    expect(installSpy).not.toHaveBeenCalled();
    // The key typed for the old address is not carried over to the new one.
    expect(screen.getByLabelText(/access token/i)).toHaveValue("");
  });

  it("shows added rights again before installing the same image", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const image = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"9".repeat(64)}`;
    const shownPlan: PlanPreview = {
      kind: "container",
      url: null,
      image,
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      entry: FETCH_ENTRY,
      plan_hash: "network-only",
    };
    vi.spyOn(api, "getMarketPlan").mockResolvedValue(shownPlan);
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok_more",
      expires_at: 9999999999,
      preview: { ...shownPlan, permissions: ["network", "filesystem"], plan_hash: "more-rights" },
    });
    const installSpy = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    expect(await screen.findByTestId("install-permissions")).toHaveTextContent(
      "Needs internet access.",
    );
    expect(screen.getByTestId("install-permissions")).not.toHaveTextContent("own files");
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/changed since you opened it/i);
    expect(screen.getByTestId("install-permissions")).toHaveTextContent(
      "write access to its own files",
    );
    expect(installSpy).not.toHaveBeenCalled();
  });

  it("shows the plan again when the hub refuses an install that changed in between", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const before: PlanPreview = {
      kind: "container",
      url: null,
      image: `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"e".repeat(64)}`,
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      entry: FETCH_ENTRY,
      plan_hash: "before",
    };
    const after: PlanPreview = {
      ...before,
      image: `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"f".repeat(64)}`,
      entry: FETCH_ENTRY,
      plan_hash: "after",
    };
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
      new ApiError("/api/market/entry/palaia.fetch/install", 409, {
        detail: "what 'Fetch' would install changed since you reviewed it.",
        code: "plan_changed",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    await screen.findByTestId("install-plan");
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    await waitFor(() =>
      expect(screen.getByTestId("install-version")).toHaveTextContent(after.image!),
    );
    expect(screen.getByTestId("install-version")).toBeVisible();
    expect(planSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("alert")).toHaveTextContent(/changed since you opened it/i);
  });

  it("shows the exact version of a container add-on palaia has not reviewed, and only then", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const pinned = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"b".repeat(64)}`;
    const plan: PlanPreview = {
      kind: "container",
      url: null,
      image: pinned,
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      entry: FETCH_ENTRY,
      plan_hash: "h3",
    };
    const planSpy = vi.spyOn(api, "getMarketPlan").mockResolvedValue(plan);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));

    await waitFor(() => expect(planSpy).toHaveBeenCalledWith("palaia.fetch"));
    expect(await screen.findByTestId("install-plan")).toHaveTextContent("Runs on this server");
    expect(screen.getByTestId("install-permissions")).toHaveTextContent("Needs internet access.");
    expect(screen.queryByTestId("install-version")).toBeNull();
    expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled();

    planSpy.mockResolvedValue({ ...plan, entry: { ...FETCH_ENTRY, provenance: "curated" } });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(await screen.findByRole("button", { name: /^install$/i }));
    expect(await screen.findByTestId("install-version")).toHaveTextContent(pinned);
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
    fireEvent.click(await screen.findByRole("button", { name: "Set up" }));
    expect(screen.queryByRole("button", { name: /^install$/i })).not.toBeInTheDocument();

    expect(
      await screen.findByRole("link", { name: /go to ai apps/i }),
    ).toHaveAttribute("href", "/apps");
    expect(
      screen.queryByRole("button", { name: /install now/i }),
    ).not.toBeInTheDocument();
    expect(installSpy).not.toHaveBeenCalled();
  });

  it("marks what is installed on Browse, lists it last, and manages it under Installed (issue 1219)", async () => {
    const finance: MarketEntry = { ...FETCH_ENTRY, id: "palaia.finance", name: "Finance" };
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY, finance],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);

    mount(BROWSE);

    const notYet = await screen.findByText("Finance");
    const pills = () =>
      screen.getAllByText("Installed").filter((el) => el.closest('[role="tab"]') === null);
    await waitFor(() => expect(pills()).toHaveLength(1));
    expect(
      notYet.compareDocumentPosition(screen.getByText("Fetch")) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    // palaia's own container add-ons carry no origin line: the pill says it.
    expect(screen.queryByText(/on this server/)).not.toBeInTheDocument();
    // Installed: marked, and no second way to install it.
    expect(screen.getAllByRole("button", { name: "Install" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Manage" })).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Manage" }));
    expect(screen.getByRole("tab", { name: /Installed/ })).toHaveAttribute("aria-selected", "true");
    // Issue 1224: "Manage" shows that add-on, not just the tab.
    expect(document.getElementById("addon-palaia-fetch")?.closest("tr")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("keeps a card where it was once it is installed from Browse (issue 1224)", async () => {
    const finance: MarketEntry = { ...FETCH_ENTRY, id: "palaia.finance", name: "Finance" };
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY, finance],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    const installedList = vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "getMarketPlan").mockResolvedValue({
      kind: "container",
      url: null,
      image: "img@sha256:" + "d".repeat(64),
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      entry: FETCH_ENTRY,
      plan_hash: "h",
    });
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok",
      expires_at: 9999999999,
      preview: {
        kind: "container",
        url: null,
        image: "img@sha256:" + "d".repeat(64),
        permissions: ["network"],
        config_schema: FETCH_ENTRY.config_schema,
        entry: FETCH_ENTRY,
        plan_hash: "h",
      },
    });
    vi.spyOn(api, "installMarketEntry").mockImplementation(async () => {
      installedList.mockResolvedValue([INSTALLED_FETCH]);
      return INSTALLED_FETCH;
    });

    mount(BROWSE);
    const fetchName = await screen.findByText("Fetch");
    expect(
      fetchName.compareDocumentPosition(screen.getByText("Finance")) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Install" })[0]!);
    fireEvent.click(await screen.findByRole("button", { name: /install now/i }));
    expect(await screen.findByRole("button", { name: "Manage" })).toBeInTheDocument();
    // Fetch is installed now, and still first.
    expect(
      screen.getByText("Fetch").compareDocumentPosition(screen.getByText("Finance")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("opens an add-on installed already from ?install= under Installed (issue 1224)", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);

    mount("/add-ons?install=palaia.fetch");

    await waitFor(() =>
      expect(screen.getByRole("tab", { name: /Installed/ })).toHaveAttribute("aria-selected", "true"),
    );
    await waitFor(() =>
      expect(document.getElementById("addon-palaia-fetch")?.closest("tr")).toHaveAttribute(
        "aria-current",
        "true",
      ),
    );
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

    installable();

    mount("/add-ons?install=palaia.fetch");

    expect(await screen.findByText("Fetch")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Browse" })).toHaveAttribute("aria-selected", "true");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled(),
    );
  });

  it("says why an add-on cannot be installed and looks again on request", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "getMarketPlan")
      .mockRejectedValueOnce(new ApiError("/x", 502, { detail: "the image is not reachable" }))
      .mockResolvedValue(CONTAINER_PLAN);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/can't install it/i);
    expect(screen.queryByRole("button", { name: /install now/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled(),
    );
    expect(screen.queryByRole("alert")).toBeNull();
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
    vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    const consentSpy = vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok-1",
      expires_at: 0,
      preview: {
        kind: "container",
        url: null,
        image: pinned,
        permissions: ["network", "filesystem"],
        config_schema: FETCH_ENTRY.config_schema,
        entry: { ...FETCH_ENTRY, container: { port: 1, path: "/mcp", web_port: null, memory_mb: 2048 } },
        plan_hash: "h",
      },
    });
    const updateSpy = vi.spyOn(api, "updateInstalledAddon").mockResolvedValue({
      ...INSTALLED_FETCH,
      update_available: false,
    });

    mount("/add-ons");

    expect(await screen.findByText("Running")).toBeInTheDocument();
    // One group needs no heading.
    expect(screen.queryByRole("rowheader", { name: "Add-ons" })).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));

    // ADR-008: the new version is shown and confirmed before it runs.
    const dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(consentSpy).toHaveBeenCalledWith("palaia.fetch");
    // Issue 1217: in words — the version, not the digest; rights by meaning.
    expect(dialog).toHaveTextContent(
      "Fetch 1.1.0 is ready. The add-on restarts briefly and keeps all its data.",
    );
    expect(within(dialog).getByTestId("update-permissions")).toHaveTextContent(
      "Needs internet access, write access to its own files.",
    );
    expect(within(dialog).getByTestId("update-memory")).toHaveTextContent("Uses up to 2 GB of memory.");
    // The exact image the owner agrees to stays one click away (ADR-008).
    fireEvent.click(within(dialog).getByText("Technical details"));
    expect(within(dialog).getByText(pinned)).toBeVisible();
    expect(updateSpy).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Update add-on" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("palaia-fetch", "tok-1"));
  });

  it("shows the image open when the update comes from elsewhere or is not reviewed (issue 1223)", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);
    const entrySpy = vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    const consentWith = (image: string, entry: MarketEntry) => ({
      token: "tok-3",
      expires_at: 0,
      preview: {
        kind: "container" as const,
        url: null,
        image,
        permissions: [],
        config_schema: FETCH_ENTRY.config_schema,
        entry,
        plan_hash: "h",
      },
    });
    const consentSpy = vi.spyOn(api, "issueMarketConsent");
    const open = async (image: string, entry: MarketEntry = FETCH_ENTRY) => {
      consentSpy.mockResolvedValue(consentWith(image, entry));
      fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
      return screen.findByRole("dialog", { name: "Update Fetch?" });
    };
    const close = (dialog: HTMLElement) =>
      fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    mount("/add-ons");

    // The same tag from another repository: said outright, the image shown.
    const moved = `ghcr.io/someone-else/addon-fetch:1.1.0@sha256:${"b".repeat(64)}`;
    let dialog = await open(moved);
    expect(within(dialog).getByTestId("update-source")).toHaveTextContent(
      "This version comes from another source: ghcr.io/someone-else/addon-fetch (until now: ghcr.io/palaia/addon-fetch).",
    );
    expect(within(dialog).getByText(moved)).toBeVisible();
    close(dialog);

    // The installed tag again with a new digest: the version shows no change.
    const repinned = `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"c".repeat(64)}`;
    dialog = await open(repinned);
    expect(within(dialog).queryByTestId("update-source")).toBeNull();
    expect(within(dialog).getByText(repinned)).toBeVisible();
    close(dialog);

    // An entry palaia has not reviewed: the preview says so, and nothing
    // read separately can say otherwise (rc24 review B11).
    const newer = `ghcr.io/palaia/addon-fetch:1.1.0@sha256:${"d".repeat(64)}`;
    dialog = await open(newer, {
      ...FETCH_ENTRY,
      name: "Fetch by someone",
      provenance: "curated",
      verified: false,
    });
    expect(within(dialog).getByText(newer)).toBeVisible();
    expect(within(dialog).getByTestId("update-origin")).toHaveTextContent("Fetch by someone");
    expect(within(dialog).getByText("Not reviewed by palaia")).toBeInTheDocument();
    close(dialog);

    // palaia's own add-on, a new version from the same place: one click away.
    dialog = await open(newer);
    expect(within(dialog).queryByTestId("update-origin")).toBeNull();
    expect(within(dialog).queryByText("Not reviewed by palaia")).toBeNull();
    expect(entrySpy).not.toHaveBeenCalled();
    expect(within(dialog).queryByTestId("update-source")).toBeNull();
    expect(within(dialog).getByText(newer)).not.toBeVisible();
  });

  it("shows which settings an update keeps, deletes or cannot carry over (rc16 H4.2)", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    const installed: InstalledAddon = {
      ...INSTALLED_FETCH,
      settings: { USER_AGENT: "plain", API_KEY: "secret", TOKEN: "secret" },
      config_schema: { type: "object", properties: { api_key: { type: "secret", title: "API key" } } },
    };
    const listSpy = vi.spyOn(api, "listInstalledAddons").mockResolvedValue([installed]);
    const consent = (properties: MarketConfigSchema["properties"], required: string[] = []) => ({
      token: "tok-2",
      expires_at: 0,
      preview: {
        kind: "container" as const,
        url: null,
        image: "ghcr.io/palaia/addon-fetch:1.1.0@sha256:" + "b".repeat(64),
        permissions: [],
        config_schema: { type: "object" as const, properties, required },
        entry: FETCH_ENTRY,
        plan_hash: "h2",
      },
    });
    const consentSpy = vi
      .spyOn(api, "issueMarketConsent")
      .mockResolvedValue(
        consent({ user_agent: { type: "string" }, token: { type: "secret" }, region: {} }),
      );
    const updateSpy = vi.spyOn(api, "updateInstalledAddon").mockResolvedValue(INSTALLED_FETCH);

    mount("/add-ons");
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    let dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    const settings = within(dialog).getByTestId("update-settings");
    // Issue #1224: not while one is deleted or cannot be carried over.
    expect(settings).not.toHaveTextContent("Your settings stay as they are.");
    // A dropped setting by the title its form showed, never its environment name.
    expect(settings).toHaveTextContent("No longer needed, so palaia deletes: API key.");
    expect(settings).not.toHaveTextContent("API_KEY");
    // An optional new setting needs nothing now.
    expect(settings).toHaveTextContent("This version has new settings.");
    expect(within(dialog).getByRole("button", { name: "Update add-on" })).toBeEnabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // Every setting carried over as it is: then, and only then, it says so.
    consentSpy.mockResolvedValue(
      consent({
        user_agent: { type: "string" },
        token: { type: "secret" },
        api_key: { type: "secret", title: "API key" },
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(within(dialog).getByTestId("update-settings")).toHaveTextContent(
      "Your settings stay as they are.",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // A new setting the owner must fill in is named, by its title.
    consentSpy.mockResolvedValue(
      consent(
        { user_agent: { type: "string" }, token: { type: "secret" }, region: { title: "Region" } },
        ["region"],
      ),
    );
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(within(dialog).getByTestId("update-settings")).toHaveTextContent(
      "Afterwards, set these under Settings: Region.",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // The installed version's form has it too and it is empty (issue 1314): the
    // new version would stop without it, so it is entered before the update.
    listSpy.mockResolvedValue([{ ...installed, config_schema: { type: "object", properties: { region: {} } } }]);
    cleanup();
    mount("/add-ons");
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "This version does not run without: Region. Enter it under Settings first, then update.",
    );
    expect(within(dialog).getByTestId("update-settings")).not.toHaveTextContent("Afterwards");
    expect(within(dialog).getByRole("button", { name: "Update add-on" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // Empty too, but required as a secret from now on: entered before the
    // update, the installed version would keep it as plain text.
    consentSpy.mockResolvedValue(
      consent(
        { user_agent: { type: "string" }, token: { type: "secret" }, region: { type: "secret" } },
        ["region"],
      ),
    );
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "This version stores region differently.",
    );
    expect(dialog).not.toHaveTextContent("Enter it under Settings first");
    expect(within(dialog).getByRole("button", { name: "Update add-on" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // A secret that the new version keeps as a plain value cannot be carried over.
    consentSpy.mockResolvedValue(consent({ user_agent: { type: "string" }, token: {} }));
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "This version stores token differently.",
    );
    expect(within(dialog).getByRole("button", { name: "Update add-on" })).toBeDisabled();
    expect(updateSpy).not.toHaveBeenCalled();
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

  it("follows an add-on on this server until it runs", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    const addon = { ...INSTALLED_FETCH, kind: "container" as const, update_available: false };
    const list = vi
      .spyOn(api, "listInstalledAddons")
      .mockResolvedValueOnce([{ ...addon, up: false, status: "palaia is starting it again." }])
      .mockResolvedValue([{ ...addon, up: true, status: "connected" }]);

    mount("/add-ons");

    expect(await screen.findByText(/palaia is starting it again/)).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(10_000);
    await waitFor(() => expect(screen.queryByText(/palaia is starting it again/)).toBeNull());
    // It runs: nothing to look for any more.
    const asked = list.mock.calls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(list.mock.calls.length).toBe(asked);
  });

  it("shows the route an add-on reports and follows it while it is not direct (issue 1204)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, update_available: false },
      {
        ...INSTALLED_FETCH,
        upstream_key: "palaia-browser",
        name: "Browser",
        update_available: false,
        route: {
          route: "proxy",
          target: "proxy socks5://proxy.example.net:1080",
          state: "starting",
        },
      },
    ]);
    const routeSpy = vi
      .spyOn(api, "installedAddonRoute")
      .mockResolvedValueOnce({
        route: {
          route: "proxy",
          target: "proxy socks5://proxy.example.net:1080",
          state: "unreachable",
          detail: "proxy refused the user name or password",
        },
      })
      .mockResolvedValue({ route: { route: "direct" } });

    mount("/add-ons");

    expect(await screen.findByTestId("addon-route")).toHaveTextContent(
      "Route: proxy socks5://proxy.example.net:1080 · being checked",
    );
    // Only the add-on that reports a route shows one.
    expect(screen.getAllByTestId("addon-route")).toHaveLength(1);

    await vi.advanceTimersByTimeAsync(10_000);
    expect(routeSpy).toHaveBeenCalledWith("palaia-browser");
    expect(await screen.findByTestId("addon-route")).toHaveTextContent(
      "Route: proxy socks5://proxy.example.net:1080 · unreachable: proxy refused the user name or password",
    );

    await vi.advanceTimersByTimeAsync(10_000);
    // The server's own connection is no news: the line goes.
    await waitFor(() => expect(screen.queryByTestId("addon-route")).toBeNull());
    // The direct route has nothing to follow.
    const asked = routeSpy.mock.calls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(routeSpy.mock.calls.length).toBe(asked);
  });

  it("keeps following a route when one poll answers without it (issue 1208)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      {
        ...INSTALLED_FETCH,
        upstream_key: "palaia-browser",
        name: "Browser",
        update_available: false,
        route: { route: "tailscale", target: "exit node home-box", state: "starting" },
      },
    ]);
    const routeSpy = vi
      .spyOn(api, "installedAddonRoute")
      // The add-on restarted: its health log is empty for a moment.
      .mockResolvedValueOnce({ route: null })
      .mockResolvedValue({
        route: { route: "tailscale", target: "exit node home-box", state: "reachable" },
      });

    mount("/add-ons");

    expect(await screen.findByTestId("addon-route")).toHaveTextContent(
      "Route: exit node home-box · being checked",
    );
    await vi.advanceTimersByTimeAsync(10_000);
    expect(routeSpy).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByTestId("addon-route")).toBeNull());

    await vi.advanceTimersByTimeAsync(10_000);
    expect(routeSpy).toHaveBeenCalledTimes(2);
    expect(await screen.findByTestId("addon-route")).toHaveTextContent(
      "Route: exit node home-box · reachable",
    );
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

    fireEvent.click(await screen.findByRole("button", { name: "Remove Fetch" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));

    await waitFor(() =>
      expect(uninstallSpy).toHaveBeenCalledWith("palaia-fetch", 1_700_000_000, false),
    );
  });
});

const INSTALLED_FINANCE: InstalledAddon = {
  ...INSTALLED_FETCH,
  upstream_key: "acme-finance",
  entry_id: "acme.finance",
  name: "Finance",
  current_ref: "ghcr.io/palaia/addon-fetch:1.0.0",
  update_available: false,
  settings: { REGION: "plain", API_KEY: "secret" },
  config_schema: {
    type: "object",
    properties: {
      region: { type: "string", title: "Region" },
      api_key: { type: "secret", title: "Market data key" },
    },
    required: ["api_key"],
  },
  config: { region: "eu" },
  secrets_set: ["api_key"],
};

describe("changing an installed add-on's settings (issue 844)", () => {
  function listed(addon: InstalledAddon) {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayUpstreams").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([addon]);
  }

  it("opens the install form filled in, keeps a saved key left empty, and saves", async () => {
    listed(INSTALLED_FINANCE);
    const save = vi.spyOn(api, "changeAddonSettings").mockResolvedValue(INSTALLED_FINANCE);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Settings of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Settings of Finance" });
    expect(within(dialog).getByText(/keeps its stored data/i)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^region/i)).toHaveValue("eu");
    // The saved key is never shown, only that there is one.
    const key = within(dialog).getByLabelText(/market data key/i);
    expect(key).toHaveValue("");
    expect(within(dialog).getByText(/a value is saved/i)).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/^region/i), { target: { value: "us" } });
    const confirm = within(dialog).getByRole("button", { name: "Save settings" });
    // A required key that is saved counts as filled in.
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("acme-finance", { config: { region: "us" }, clear: [] }),
    );
  });

  it("replaces or removes a saved key", async () => {
    listed(INSTALLED_FINANCE);
    const save = vi.spyOn(api, "changeAddonSettings").mockResolvedValue(INSTALLED_FINANCE);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Settings of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Settings of Finance" });
    fireEvent.change(within(dialog).getByLabelText(/market data key/i), {
      target: { value: "sk-new" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save settings" }));
    await waitFor(() =>
      expect(save).toHaveBeenLastCalledWith("acme-finance", {
        config: { api_key: "sk-new" },
        clear: [],
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Settings of Finance" }));
    const again = await screen.findByRole("dialog", { name: "Settings of Finance" });
    fireEvent.click(within(again).getByRole("checkbox", { name: "Remove the saved value" }));
    expect(within(again).getByLabelText(/market data key/i)).toBeDisabled();
    // The key is required: without a saved one the form is incomplete.
    expect(within(again).getByRole("button", { name: "Save settings" })).toBeDisabled();
  });

  it("sends only the settings changed in this dialog (issue 1092)", async () => {
    // Two dialogs start from the same values: one that changes only the key
    // must not send the old region back over a region another one changed.
    listed({ ...INSTALLED_FINANCE, config: { region: "eu", tier: "pro" } });
    const save = vi.spyOn(api, "changeAddonSettings").mockResolvedValue(INSTALLED_FINANCE);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Settings of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Settings of Finance" });
    const region = within(dialog).getByLabelText(/^region/i);
    // Changed and changed back: not an edit.
    fireEvent.change(region, { target: { value: "us" } });
    fireEvent.change(region, { target: { value: "eu" } });
    fireEvent.change(within(dialog).getByLabelText(/market data key/i), {
      target: { value: "sk-new" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save settings" }));

    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("acme-finance", {
        config: { api_key: "sk-new" },
        clear: [],
      }),
    );
  });

  it("shows the hub's reason when it refuses the settings, and keeps the dialog open", async () => {
    listed(INSTALLED_FINANCE);
    vi.spyOn(api, "changeAddonSettings").mockRejectedValue(
      new ApiError("/api/market/installed/acme-finance/settings", 400, {
        detail: "Finance stopped right after starting (exit code 1).",
      }),
    );

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Settings of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Settings of Finance" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save settings" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/stopped right after/i);
  });

  it("offers no settings for an add-on without any", async () => {
    listed({ ...INSTALLED_FETCH, config_schema: {}, update_available: false });

    mount("/add-ons");

    await screen.findByRole("button", { name: "Remove Fetch" });
    expect(screen.queryByRole("button", { name: /^settings of/i })).not.toBeInTheDocument();
  });

  it("speaks German when the browser asks for it", async () => {
    vi.stubGlobal("navigator", { ...navigator, languages: ["de-DE", "de"], language: "de-DE" });
    listed(INSTALLED_FINANCE);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Einstellungen von Finance" }));
    expect(screen.getByRole("button", { name: "Finance entfernen" })).toBeInTheDocument();
    const dialog = await screen.findByRole("dialog", { name: "Einstellungen von Finance" });
    expect(within(dialog).getByText(/ein wert ist gespeichert/i)).toBeInTheDocument();
    expect(
      within(dialog).getByRole("checkbox", { name: "Gespeicherten Wert entfernen" }),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Einstellungen speichern" })).toBeEnabled();
    vi.unstubAllGlobals();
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
    vi.spyOn(api, "getMarketPlan").mockResolvedValue({
      kind: "http",
      url: "https://tracker.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: {
        type: "object",
        properties: {
          ...MANUAL_SECRET_ENTRY.config_schema!.properties,
          region: { type: "string", title: "Region" },
        },
        required: ["token"],
      },
      entry: FETCH_ENTRY,
      plan_hash: "h",
    });

    mount();
    await screen.findAllByRole("button", { name: /^install$/i });
    for (const button of screen.getAllByRole("button", { name: /^install$/i })) {
      fireEvent.click(button);
    }
    await screen.findByRole("button", { name: /install now/i });
    await screen.findByLabelText(/access token/i);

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

describe("what Add-ons says it is showing (issue 409, rc16 owner decision)", () => {
  function mockBrowse(notes: Record<string, string>, stale = false) {
    const search = vi
      .spyOn(api, "searchMarket")
      .mockResolvedValue({ entries: [FETCH_ENTRY], stale, notes });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    return search;
  }

  it("names what it offers, how to add another tool by hand, and keeps the hub's note", async () => {
    mockBrowse({
      curated:
        "No curated add-on index is configured for this hub. An operator can set `market.index_url`.",
    });

    mount();

    expect(await screen.findByTestId("browse-intro")).toHaveTextContent(
      "palaia's official add-ons and the tools you added yourself.",
    );
    expect(screen.getByRole("button", { name: "Add a tool" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Learn more" })).toHaveAttribute(
      "href",
      expect.stringContaining("/marketplace/"),
    );
    // The hub's note for whoever runs the server: folded, at the end.
    const note = await screen.findByText(/no curated add-on index is configured/i);
    expect(note.textContent).not.toContain("`");
    expect(note).not.toBeVisible();
    expect(
      screen.getByText("Fetch").compareDocumentPosition(screen.getByText("For the server admin")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.queryByText(/couldn't reach every source/i)).not.toBeInTheDocument();
  });

  it("names the reviewed list when the server follows one", async () => {
    mockBrowse({});

    mount();

    expect(await screen.findByTestId("browse-intro")).toHaveTextContent(
      /the add-ons of the list this server follows/i,
    );
    expect(screen.queryByText("For the server admin")).not.toBeInTheDocument();
  });

  it("offers no registry filter and asks every source at once", async () => {
    const search = mockBrowse({});

    mount();

    await screen.findByText("Fetch");
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/registry|public/i);
    expect(search).toHaveBeenCalledWith("", undefined, expect.any(AbortSignal));
  });

  it("says how to add a tool by hand when nothing matches", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    expect(await screen.findByText("No add-ons match")).toBeInTheDocument();
    expect(screen.getByText(/add the tool by its address/i)).toBeInTheDocument();
    // Both ways to add one: the bar's button and the empty state's.
    expect(screen.getAllByRole("button", { name: "Add a tool" })).toHaveLength(2);
  });
});

describe("Add-ons in German (issue 704)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("speaks German when the browser asks for it", async () => {
    vi.stubGlobal("navigator", { ...navigator, languages: ["de-DE", "de"], language: "de-DE" });
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: { curated: "No curated add-on index is configured for this hub." },
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    expect(await screen.findByRole("tab", { name: "Entdecken" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByTestId("browse-intro")).toHaveTextContent(
      /die offiziellen add-ons von palaia/i,
    );
    expect(await screen.findByRole("button", { name: "Installieren" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tool hinzufügen" })).toBeInTheDocument();
    expect(screen.getByText("Für die Server-Verwaltung")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Install" })).not.toBeInTheDocument();
  });
});

describe("the official add-on catalog's status (issue 409)", () => {
  const CATALOG: OfficialCatalogStatus = {
    source: "online",
    generated_at: "2026-12-20T10:00:00Z",
    ok: true,
    checked_at: "2026-12-21T09:00:00Z",
    problem: "",
    address: "https://get.palaia.ai/addons",
    held_back: [],
    summary: "",
  };

  function browse(catalog: OfficialCatalogStatus) {
    const search = vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      stale: false,
      notes: {},
      catalog,
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    mount();
    return search;
  }

  it("shows no catalog line while the catalog is current", async () => {
    browse(CATALOG);
    await screen.findByText("Fetch");
    expect(screen.queryByTestId("catalog-status")).not.toBeInTheDocument();
    expect(screen.queryByText(/signature/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Couldn't check for new add-on versions")).not.toBeInTheDocument();
  });

  it("warns when it fell back to the saved copy, says why, and checks again", async () => {
    const search = browse({
      ...CATALOG,
      source: "saved",
      ok: false,
      problem: "get.palaia.ai: index host answered HTTP 502",
    });
    const refresh = vi
      .spyOn(api, "refreshMarketCatalog")
      .mockResolvedValue({ status: "refreshed", catalog: CATALOG });

    expect(await screen.findByText("Couldn't check for new add-on versions")).toBeInTheDocument();
    expect(screen.getByText(/shows the one it last loaded online, from .*2026/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing is installed from a catalog palaia could not check/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("For the server admin"));
    expect(screen.getByText(/HTTP 502/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2));
  });

  it("shows the updates a newly checked catalog has for installed add-ons", async () => {
    browse({ ...CATALOG, source: "saved", ok: false, problem: "HTTP 502" });
    const installed = vi
      .spyOn(api, "listInstalledAddons")
      .mockResolvedValue([{ ...INSTALLED_FETCH, update_available: false }]);
    vi.spyOn(api, "refreshMarketCatalog").mockImplementation(async () => {
      installed.mockResolvedValue([{ ...INSTALLED_FETCH, update_available: true }]);
      return { status: "refreshed", catalog: CATALOG };
    });

    const check = await screen.findByRole("button", { name: "Check again" });
    expect(screen.getByRole("tab", { name: /Installed/ })).not.toHaveTextContent("1");
    fireEvent.click(check);
    await waitFor(() => expect(screen.getByRole("tab", { name: /Installed/ })).toHaveTextContent("1"));
  });

  it("names the bundled catalog when nothing was ever loaded online", async () => {
    browse({ ...CATALOG, source: "bundled", ok: false, problem: "network error" });
    expect(await screen.findByText(/shows the one that came with this palaia version/)).toBeInTheDocument();
  });

  it("names add-ons held back because they need a newer palaia", async () => {
    browse({ ...CATALOG, held_back: ["palaia.browser"] });
    expect(await screen.findByText("Some add-ons need a newer palaia")).toBeInTheDocument();
    expect(screen.getByText(/needs a newer palaia: palaia.browser/)).toBeInTheDocument();
  });
});

/** Review 2026-12-23 (both reviews, owner: "Alle Befunde umsetzen"). */
const CONTAINER_PLAN: PlanPreview = {
  kind: "container",
  url: null,
  image: `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"a".repeat(64)}`,
  permissions: ["network"],
  config_schema: FETCH_ENTRY.config_schema,
  entry: FETCH_ENTRY,
  plan_hash: "plan",
};

function installable(plan: PlanPreview = CONTAINER_PLAN) {
  vi.spyOn(api, "getMarketPlan").mockResolvedValue(plan);
  vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
    token: "tok",
    expires_at: 9999999999,
    preview: plan,
  });
}

describe("removing keeps the data unless the owner says otherwise", () => {
  it("keeps a container add-on's data, names it, and deletes it only when ticked", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, update_available: false, data_note: "your portfolio and watchlists" },
    ]);
    const uninstall = vi.spyOn(api, "uninstallAddon").mockResolvedValue(undefined);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Remove Fetch" }));
    let dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    expect(dialog).toHaveTextContent(
      "Its data (your portfolio and watchlists) stays on this server and is back when you install it again.",
    );
    expect(dialog).toHaveTextContent(/keys you entered for it are deleted/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));
    await waitFor(() => expect(uninstall).toHaveBeenCalledWith("palaia-fetch", 1_700_000_000, false));
    expect(
      await screen.findByText("Fetch is removed. Its data stays on this server."),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remove Fetch" }));
    dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    // A new dialog starts with the data kept.
    const box = within(dialog).getByRole("checkbox", {
      name: "Also delete its data (your portfolio and watchlists) for good",
    });
    expect(box).not.toBeChecked();
    fireEvent.click(box);
    expect(within(dialog).queryByRole("button", { name: "Remove add-on" })).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove with its data" }));
    await waitFor(() => expect(uninstall).toHaveBeenLastCalledWith("palaia-fetch", 1_700_000_000, true));
  });

  it("offers no data box for an add-on that keeps nothing here", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      {
        ...INSTALLED_FETCH,
        upstream_key: "acme-tracker",
        name: "Tracker",
        kind: "remote",
        installed_ref: "https://tracker.example.com/mcp",
        update_available: false,
      },
    ]);
    const uninstall = vi.spyOn(api, "uninstallAddon").mockResolvedValue(undefined);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Remove Tracker" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Tracker?" });
    expect(within(dialog).queryByRole("checkbox")).toBeNull();
    expect(dialog).not.toHaveTextContent(/stays on this server/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));
    await waitFor(() => expect(uninstall).toHaveBeenCalledWith("acme-tracker", 1_700_000_000, false));
    expect(await screen.findByText("Tracker is removed.")).toBeInTheDocument();
  });

  it("lists kept data even with nothing installed, links to install it again, and deletes it", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const kept = vi.spyOn(api, "listKeptAddonData").mockResolvedValue([
      { addon_key: "palaia-finance", entry_id: "palaia.finance", name: "Finance", removed_at: 1_766_000_000, removal_id: "first" },
    ]);
    const remove = vi.spyOn(api, "deleteKeptAddonData").mockResolvedValue(undefined);

    mount("/add-ons");

    expect(await screen.findByText("No add-ons installed")).toBeInTheDocument();
    const section = await screen.findByTestId("kept-data");
    expect(screen.getByRole("heading", { name: "Kept data" })).toBeInTheDocument();
    expect(within(section).getByText(/^Removed on /)).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: "Install again" })).toHaveAttribute(
      "href",
      "/add-ons?install=palaia.finance",
    );

    kept.mockResolvedValue([]);
    fireEvent.click(within(section).getByRole("button", { name: "Delete the data of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete the data of Finance for good?" });
    expect(remove).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete data" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("palaia-finance", "first"));
    await waitFor(() => expect(screen.queryByTestId("kept-data")).toBeNull());
  });

  it("offers only to delete data palaia does not know the add-on of", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "listKeptAddonData").mockResolvedValue([
      { addon_key: "acme-tool", entry_id: "", name: "acme-tool", removed_at: 1_766_000_000, removal_id: "first" },
    ]);

    mount("/add-ons");

    const section = await screen.findByTestId("kept-data");
    expect(within(section).getByText(/^palaia does not know which add-on left this data/)).toBeInTheDocument();
    expect(within(section).queryByText(/^Removed on /)).toBeNull();
    expect(within(section).queryByRole("link", { name: "Install again" })).toBeNull();
    expect(within(section).getByRole("button", { name: "Delete the data of acme-tool" })).toBeInTheDocument();
  });
});

describe("where an add-on comes from (owner decisions 2026-12-12 and 2026-12-28)", () => {
  it("marks only what is not palaia's own, whatever another list claims", async () => {
    const listed: MarketEntry = {
      ...FETCH_ENTRY,
      id: "other.fetch",
      name: "Other Fetch",
      provenance: "curated",
      verified: true,
    };
    vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY, listed, MANUAL_SECRET_ENTRY],
      stale: false,
      notes: {},
    });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);

    mount();

    const card = (name: string) => screen.getByText(name).closest(".card") as HTMLElement;
    await screen.findByText("Other Fetch");
    expect(card("Fetch").querySelector(".pill")).toBeNull();
    expect(within(card("Other Fetch")).getByText("From your add-on list")).toBeInTheDocument();
    expect(within(card("Issue Tracker")).getByText("Added by you")).toBeInTheDocument();
  });
});

describe("saying only what is true after an install", () => {
  it("installs into the standard tool set even when the tool sets arrive after the panel opened", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    let resolveProfiles: (profiles: GatewayProfile[]) => void = () => undefined;
    vi.spyOn(api, "listGatewayProfiles").mockReturnValue(
      new Promise((resolve) => {
        resolveProfiles = resolve;
      }),
    );
    installable();
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);

    mount("/add-ons?install=palaia.fetch");
    const button = await screen.findByRole("button", { name: /install now/i });
    await waitFor(() => expect(button).toBeEnabled());
    await act(async () => {
      resolveProfiles([DEFAULT_PROFILE]);
    });
    fireEvent.click(button);

    await waitFor(() =>
      expect(install).toHaveBeenCalledWith(
        "palaia.fetch",
        expect.objectContaining({ profiles: ["default"] }),
      ),
    );
  });

  it("asks for tool sets only when there is no standard one", async () => {
    const team = { ...DEFAULT_PROFILE, path: "team", label: "Team" };
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const list = vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE, team]);
    installable();

    const { unmount } = mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await screen.findByTestId("install-plan");
    expect(screen.queryByRole("checkbox")).toBeNull();
    unmount();

    list.mockResolvedValue([team]);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByTestId("install-no-tool-set")).toHaveTextContent(
      "With no tool set ticked, no AI app can use it.",
    );
    fireEvent.click(screen.getByRole("checkbox", { name: "Team" }));
    expect(screen.queryByTestId("install-no-tool-set")).toBeNull();
  });

  it.each([
    [{ profiles: [] }, "Fetch is installed, but no tool set has it yet, so no AI app can use it."],
    [{ up: false }, "Fetch is installed and still starting. Installed shows when it runs."],
    [{ config_schema: null }, "Fetch is installed and running. Your AI apps can use it now."],
    [
      { config_schema: FETCH_ENTRY.config_schema },
      "Fetch is installed and running. You find its settings under Manage.",
    ],
  ] as [Partial<InstalledAddon>, string][])("after installing %o it says: %s", async (patch, text) => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    installable();
    vi.spyOn(api, "installMarketEntry").mockResolvedValue({ ...INSTALLED_FETCH, ...patch });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    const button = await screen.findByRole("button", { name: /install now/i });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);

    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it.each([
    ["signed_in", "Signed in."],
    ["sign_in_needed", "The sign-in isn't finished. Sign in again from the add-on's row."],
  ] as const)("on return from a sign-in in state %s it says: %s", async (state, text) => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const ask = vi.spyOn(api, "getUpstreamSignIn").mockResolvedValue({
      key: "acme-tracker",
      state,
      issuer: null,
      scopes: [],
      step_up_scopes: [],
      expires_at: null,
      client: null,
      detail: "",
      acts_as_owner: true,
    });

    mount("/add-ons?signed_in=acme-tracker");

    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(ask).toHaveBeenCalledWith("acme-tracker");
  });
});

const HAND_CONNECTED: GatewayUpstream = {
  key: "acme-notes",
  kind: "http",
  display_name: "Acme Notes",
  namespace: "acme_notes",
  enabled: true,
  target: "https://notes.example.com/mcp",
  profiles: ["default"],
  up: true,
  status: "Connected.",
  checked_at: null,
  tools: [],
  secret_names: [],
  tool_renames: {},
  sign_in: {
    key: "acme-notes",
    state: "signed_in",
    issuer: null,
    scopes: [],
    step_up_scopes: [],
    expires_at: null,
    client: null,
    detail: "Signed in.",
    acts_as_owner: true,
  },
};

describe("the Installed tab stays honest about its own state", () => {
  it("says a refresh failed and keeps the rows it has, the hand-connected ones too", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons")
      .mockResolvedValueOnce([{ ...INSTALLED_FETCH, update_available: false }])
      .mockRejectedValue(new Error("offline"));
    vi.spyOn(api, "listGatewayUpstreams")
      .mockResolvedValueOnce([HAND_CONNECTED])
      .mockRejectedValue(new Error("offline"));
    vi.spyOn(api, "uninstallAddon").mockResolvedValue(undefined);

    mount("/add-ons");

    expect(await screen.findByText("Acme Notes")).toBeInTheDocument();
    expect(screen.queryByText("Couldn't refresh the status")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Remove Fetch" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));

    expect(await screen.findByText("Couldn't refresh the status")).toBeInTheDocument();
    expect(screen.getByText("What you see may be out of date.")).toBeInTheDocument();
    expect(screen.getByText("Acme Notes")).toBeInTheDocument();
    expect(screen.getByTestId("other-sign-ins")).toBeInTheDocument();
    expect(screen.getByRole("rowheader", { name: "Connected directly" })).toBeInTheDocument();
  });

  it("shows tools and version, the hub's reason when down, tool sets, and a missing tool set", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([
      DEFAULT_PROFILE,
      { ...DEFAULT_PROFILE, path: "team", label: "Team" },
    ]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      {
        ...INSTALLED_FETCH,
        update_available: false,
        tool_count: 24,
        installed_ref: `ghcr.io/palaia/addon-fetch:0.2.0@sha256:${"a".repeat(64)}`,
        route: { route: "direct" },
      },
      {
        ...INSTALLED_FETCH,
        upstream_key: "palaia-x",
        name: "X",
        up: false,
        status: "Can't reach it: connection refused.",
        update_available: false,
        profiles: ["default", "team"],
      },
      { ...INSTALLED_FETCH, upstream_key: "palaia-yonder", name: "Yonder", update_available: false, profiles: [] },
    ]);

    mount("/add-ons");

    const cells = (name: string) =>
      within(screen.getByRole("rowheader", { name: new RegExp(`^${name}`) }).closest("tr")!)
        .getAllByRole("cell")
        .slice(0, 3)
        .map((cell) => cell.textContent);
    await screen.findByRole("rowheader", { name: /^X/ });
    expect(cells("Fetch")).toEqual(["Running", "0.2.0", "24"]);
    expect(cells("X")).toEqual(["Not running", "1.0.0", "–"]);
    expect(cells("Yonder")).toEqual(["Running", "1.0.0", "–"]);
    expect(screen.getByTestId("addon-reason")).toHaveTextContent("Can't reach it: connection refused.");
    // No latency anywhere, and the server's own connection is no news.
    expect(document.body.textContent).not.toMatch(/\bms\)/);
    expect(screen.queryByTestId("addon-route")).toBeNull();
    expect(screen.getAllByTestId("addon-tool-sets")).toHaveLength(1);
    expect(screen.getByTestId("addon-tool-sets")).toHaveTextContent("Tool sets: default, Team");
    expect(screen.getAllByTestId("addon-no-tool-set")).toHaveLength(1);
    expect(screen.getByTestId("addon-no-tool-set")).toHaveTextContent(
      "No tool set has it, so no AI app can use it.",
    );
    expect(screen.getByText("Not running")).toBeInTheDocument();
  });

  it("shows an add-on whose container has just started as starting, not as an error", async () => {
    // Issue 1355: right after an update the row said "Not running" in red.
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, up: false, starting: true, status: "It takes a moment." },
    ]);

    mount("/add-ons");

    expect((await screen.findByText("Starting")).closest(".pill")).toHaveClass("pill--info");
    expect(screen.getByTestId("addon-reason")).toHaveTextContent("It takes a moment.");
    expect(screen.queryByText("Not running")).toBeNull();
  });

  it("keeps a failed update's dialog open with the reason and a fresh consent", async () => {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([INSTALLED_FETCH]);
    vi.spyOn(api, "getMarketEntry").mockResolvedValue(FETCH_ENTRY);
    const preview: PlanPreview = { ...CONTAINER_PLAN, image: "ghcr.io/palaia/addon-fetch:1.1.0@sha256:" + "b".repeat(64) };
    const consent = vi
      .spyOn(api, "issueMarketConsent")
      .mockResolvedValueOnce({ token: "tok-1", expires_at: 0, preview })
      .mockResolvedValue({ token: "tok-2", expires_at: 0, preview });
    const update = vi
      .spyOn(api, "updateInstalledAddon")
      .mockRejectedValueOnce(
        new ApiError("/api/market/installed/palaia-fetch/update", 409, {
          detail: "The consent was already used.",
        }),
      )
      .mockResolvedValue({ ...INSTALLED_FETCH, update_available: false });

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    const dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Update add-on" }));

    expect(await within(dialog).findByTestId("update-error")).toHaveTextContent(
      /didn't go through: .*consent was already used/,
    );
    await waitFor(() => expect(consent).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("dialog", { name: "Update Fetch?" })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Update add-on" }));
    await waitFor(() => expect(update).toHaveBeenLastCalledWith("palaia-fetch", "tok-2"));
  });
});

describe("Browse keeps what the owner is doing", () => {
  it("keeps an open install panel and what was typed into it when the search leaves it out", async () => {
    const finance: MarketEntry = { ...FETCH_ENTRY, id: "palaia.finance", name: "Finance" };
    vi.spyOn(api, "searchMarket").mockImplementation(async (query) => ({
      entries: query ? [FETCH_ENTRY] : [FETCH_ENTRY, finance],
      stale: false,
      notes: {},
    }));
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    installable({
      ...CONTAINER_PLAN,
      config_schema: {
        type: "object",
        properties: { region: { type: "string", title: "Region" } },
        required: ["region"],
      },
      entry: finance,
    });
    const entry = vi.spyOn(api, "getMarketEntry");

    mount();

    const card = (await screen.findByText("Finance")).closest(".card") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: "Install" }));
    fireEvent.change(await within(card).findByLabelText(/^region/i), { target: { value: "eu" } });
    fireEvent.change(screen.getByLabelText(/search add-ons/i), { target: { value: "fet" } });

    await waitFor(() =>
      expect(api.searchMarket).toHaveBeenLastCalledWith("fet", undefined, expect.any(AbortSignal)),
    );
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByText("Finance")).toBeInTheDocument();
    expect(screen.getByLabelText(/^region/i)).toHaveValue("eu");
    expect(entry).not.toHaveBeenCalled();
  });

  it("asks only for what it cannot do without and installs the rest with its defaults", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    installable({
      ...CONTAINER_PLAN,
      config_schema: {
        type: "object",
        properties: {
          region: { type: "string", title: "Region" },
          user_agent: { type: "string", title: "User agent string", default: "palaia" },
        },
        required: ["region"],
      },
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    const region = await screen.findByLabelText(/^region/i);
    expect(region).toBeVisible();
    expect(screen.queryByLabelText(/user agent string/i)).toBeNull();
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);
    const button = screen.getByRole("button", { name: /install now/i });
    expect(button).toBeDisabled();
    fireEvent.change(region, { target: { value: "eu" } });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    await waitFor(() => expect(install).toHaveBeenCalled());
    expect(install.mock.calls[0]![1].config).toEqual({ region: "eu", user_agent: "palaia" });
  });

  it("installs with the defaults in one step when nothing is required", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    installable();

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    const button = await screen.findByRole("button", { name: /install now/i });
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.queryByLabelText(/user agent string/i)).toBeNull();
  });

  it("adds a tool by its address and opens its install panel", async () => {
    const search = vi
      .spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
    const created: MarketEntry = {
      id: "manual.my-tracker",
      name: "My Tracker",
      one_liner: "Added by you. Connects to tracker.example.com.",
      kind: "remote",
      source: { type: "url", value: "https://tracker.example.com/mcp" },
      config_schema: null,
      permissions: [],
      maintainer: "tracker.example.com",
      verified: false,
      provenance: "manual",
    };
    const create = vi.spyOn(api, "createManualMarketEntry").mockImplementation(async () => {
      search.mockImplementation(async (_query, source) => ({
        entries: source === "manual" ? [{ ...created, revision: "r1" }] : [],
        stale: false,
        notes: {},
      }));
      return created;
    });
    installable({
      kind: "http",
      url: "https://tracker.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: null,
      entry: created,
      plan_hash: "manual",
    });

    mount();
    await screen.findByText("No add-ons match");
    fireEvent.click(screen.getAllByRole("button", { name: "Add a tool" })[0]!);
    const dialog = await screen.findByRole("dialog", { name: "Add a tool by its address" });
    const confirm = within(dialog).getByRole("button", { name: "Add tool" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/^name/i), { target: { value: "My Tracker" } });
    expect(confirm).toBeDisabled();
    const address = within(dialog).getByLabelText(/^address/i);
    fireEvent.change(address, { target: { value: "http://tracker.example.com/mcp" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(address, { target: { value: "https://tracker.example.com/mcp" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          id: "manual.my-tracker",
          name: "My Tracker",
          kind: "remote",
          source: { type: "url", value: "https://tracker.example.com/mcp" },
          maintainer: "tracker.example.com",
        }),
      ),
    );
    expect(await screen.findByRole("button", { name: /install now/i })).toBeInTheDocument();
    const card = screen.getByText("My Tracker").closest(".card") as HTMLElement;
    expect(await within(card).findByText("Added by you")).toBeInTheDocument();
    // Issue 1286: what was just added can be removed again right away.
    expect(within(card).getByRole("button", { name: "Remove My Tracker" })).toBeInTheDocument();
  });
});

describe("the reworked add-on page in German", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("removes and keeps data in German", async () => {
    vi.stubGlobal("navigator", { ...navigator, languages: ["de-DE", "de"], language: "de-DE" });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      { ...INSTALLED_FETCH, update_available: true, tool_count: 3, data_note: "deine Watchlists" },
    ]);
    vi.spyOn(api, "listKeptAddonData").mockResolvedValue([
      { addon_key: "palaia-x", entry_id: "palaia.x", name: "X", removed_at: 1_766_000_000, removal_id: "first" },
    ]);

    mount("/add-ons");

    expect(await screen.findByRole("button", { name: "Aktualisieren" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Aufbewahrte Daten" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Aktionen" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Fetch entfernen" }));
    const dialog = await screen.findByRole("dialog", { name: /Fetch entfernen\?/ });
    expect(
      within(dialog).getByRole("checkbox", { name: "Auch seine Daten (deine Watchlists) endgültig löschen" }),
    ).toBeInTheDocument();
  });
});

/** Independent review of rc24 (B10, B11, M5, M8, M9). */
describe("what the owner agrees to is what the hub does", () => {
  /** The listing of another source that answers under the same id. */
  const CURATED: MarketEntry = {
    ...FETCH_ENTRY,
    name: "Fetch by someone",
    one_liner: "Another source's text.",
    maintainer: "someone",
    verified: false,
    provenance: "curated",
  };

  function browse(entries: MarketEntry[]) {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries, stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([DEFAULT_PROFILE]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([]);
  }

  function installed(...addons: InstalledAddon[]) {
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    return vi.spyOn(api, "listInstalledAddons").mockResolvedValue(addons);
  }

  it("shows origin, notice and texts of the plan, not of the list (B11)", async () => {
    browse([FETCH_ENTRY]);
    installable({ ...CONTAINER_PLAN, entry: CURATED });

    mount();
    const card = (await screen.findByText("Fetch")).closest(".card") as HTMLElement;
    expect(card.querySelector(".pill")).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: "Install" }));

    expect(await within(card).findByText("Not reviewed by palaia")).toBeInTheDocument();
    expect(within(card).getByText("From your add-on list")).toBeInTheDocument();
    expect(within(card).getByText("Fetch by someone")).toBeInTheDocument();
    expect(within(card).getByText("Another source's text.")).toBeInTheDocument();
    expect(within(card).getByTestId("install-version")).toBeVisible();
  });

  it("offers no install while the plan is still loading (B11)", async () => {
    browse([FETCH_ENTRY]);
    vi.spyOn(api, "getMarketPlan").mockReturnValue(new Promise(() => {}));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByRole("button", { name: /install now/i })).toBeDisabled();
  });

  it("shows the plan again when only its origin changed (B11)", async () => {
    browse([FETCH_ENTRY]);
    installable();
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "tok",
      expires_at: 9999999999,
      preview: { ...CONTAINER_PLAN, entry: CURATED, plan_hash: "other-origin" },
    });
    const install = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await screen.findByTestId("install-plan");
    expect(screen.queryByText("Not reviewed by palaia")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByText(/changed since you opened it/i)).toBeInTheDocument();
    expect(screen.getByText("Not reviewed by palaia")).toBeInTheDocument();
    expect(install).not.toHaveBeenCalled();
  });

  /** An answer of the hub that comes when the test says so. */
  function late<T>() {
    let answer!: (value: T) => void;
    let fail!: (reason: unknown) => void;
    const promise = new Promise<T>((resolve, reject) => {
      answer = resolve;
      fail = reject;
    });
    return { promise, answer, fail };
  }

  it("ignores the answer to a panel that was closed (final review 8)", async () => {
    browse([FETCH_ENTRY]);
    const official = { ...CONTAINER_PLAN, plan_hash: "official" };
    const unreviewed = { ...CONTAINER_PLAN, entry: CURATED, plan_hash: "unreviewed" };
    vi.spyOn(api, "getMarketPlan")
      .mockResolvedValueOnce(official)
      .mockResolvedValue(unreviewed);
    const consent = late<Awaited<ReturnType<typeof api.issueMarketConsent>>>();
    vi.spyOn(api, "issueMarketConsent").mockReturnValue(consent.promise);
    const install = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await screen.findByTestId("install-plan");
    expect(screen.queryByText("Not reviewed by palaia")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByText("Fetch by someone")).toBeInTheDocument();

    // The first panel's answer: the official add-on, in a newer version.
    await act(async () =>
      consent.answer({
        token: "tok",
        expires_at: 9999999999,
        preview: { ...official, plan_hash: "official-2" },
      }),
    );

    expect(screen.getByText("Not reviewed by palaia")).toBeInTheDocument();
    expect(screen.getByText("Fetch by someone")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(install).not.toHaveBeenCalled();
  });

  it("installs nothing for a panel closed before the consent came (final review 8)", async () => {
    browse([FETCH_ENTRY]);
    installable();
    const consent = late<Awaited<ReturnType<typeof api.issueMarketConsent>>>();
    vi.spyOn(api, "issueMarketConsent").mockReturnValue(consent.promise);
    const install = vi.spyOn(api, "installMarketEntry");

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await act(async () =>
      consent.answer({ token: "tok", expires_at: 9999999999, preview: CONTAINER_PLAN }),
    );
    expect(install).not.toHaveBeenCalled();
  });

  it("ignores a plan loaded again for a panel that was closed (final review 8)", async () => {
    browse([FETCH_ENTRY]);
    installable();
    const again = late<PlanPreview>();
    vi.spyOn(api, "getMarketPlan")
      .mockResolvedValueOnce(CONTAINER_PLAN)
      .mockReturnValueOnce(again.promise)
      .mockResolvedValue({ ...CONTAINER_PLAN, entry: CURATED, plan_hash: "unreviewed" });
    vi.spyOn(api, "installMarketEntry").mockRejectedValue(
      new ApiError("/x", 409, { detail: "changed", code: "plan_changed" }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    await waitFor(() => expect(api.getMarketPlan).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByText("Fetch by someone")).toBeInTheDocument();
    await act(async () => again.answer(CONTAINER_PLAN));

    expect(screen.getByText("Not reviewed by palaia")).toBeInTheDocument();
  });

  it("says that the kept data is another add-on's and keeps what was typed (final review M2)", async () => {
    browse([MANUAL_SECRET_ENTRY]);
    installable(TRACKER_PLAN);
    const refusal = "The data under this place belongs to 'Other'. Delete it under Kept data first.";
    vi.spyOn(api, "installMarketEntry").mockRejectedValue(
      new ApiError("/x", 409, { detail: refusal, code: "kept_data" }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    fireEvent.change(await screen.findByLabelText(/access token/i), {
      target: { value: "typed-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    expect(await screen.findByText(refusal)).toBeInTheDocument();
    expect(screen.queryByText(/changed since you opened it/i)).toBeNull();
    expect(screen.getByLabelText(/access token/i)).toHaveValue("typed-key");
    expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled();
    expect(api.getMarketPlan).toHaveBeenCalledTimes(1);
  });

  it("asks a remote add-on's keys at the install when it takes one of several", async () => {
    browse([MANUAL_SECRET_ENTRY]);
    const plan: PlanPreview = {
      ...TRACKER_PLAN,
      config_schema: {
        type: "object",
        properties: {
          token: { type: "secret", title: "Access token" },
          api_key: { type: "secret", title: "API key" },
          region: { type: "string", title: "Region" },
        },
      },
    };
    installable(plan);
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    fireEvent.change(await screen.findByLabelText(/API key/), { target: { value: "k-1" } });
    expect(screen.getByLabelText(/Access token/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Region/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    await waitFor(() => expect(install).toHaveBeenCalled());
    expect(install.mock.calls[0]![1].config).toEqual({ api_key: "k-1" });
  });

  it("asks for such keys where they are typed: in the list of their choices", async () => {
    browse([MANUAL_SECRET_ENTRY]);
    installable({
      ...TRACKER_PLAN,
      config_schema: {
        type: "object",
        properties: {
          sources: {
            type: "string",
            title: "Sources",
            format: "ordered-list",
            options: [
              { value: "a", title: "Source A", secret: "api_key" },
              { value: "b", title: "Source B", secret: "signing_secret" },
            ],
          },
          api_key: { type: "secret", title: "API key" },
          signing_secret: { type: "secret", title: "Signing secret" },
        },
      },
    });
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Source A/ }));
    fireEvent.change(screen.getByLabelText(/API key/), { target: { value: "k-1" } });
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    await waitFor(() => expect(install).toHaveBeenCalled());
    expect(install.mock.calls[0]![1].config).toEqual({ sources: "a", api_key: "k-1" });
  });

  it("sends the current default of a setting it does not show, which no hash names", async () => {
    browse([FETCH_ENTRY]);
    const sized = (size: string): PlanPreview => ({
      ...CONTAINER_PLAN,
      config_schema: {
        type: "object",
        properties: { size: { type: "string", default: size }, token: { type: "secret" } },
        required: ["token"],
      },
    });
    installable(sized("small"));
    vi.spyOn(api, "issueMarketConsent").mockResolvedValue({
      token: "a",
      expires_at: 9999999999,
      preview: sized("large"),
    });
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    fireEvent.change(await screen.findByLabelText(/token/), { target: { value: "t-1" } });
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    await waitFor(() => expect(install).toHaveBeenCalled());
    expect(install.mock.calls[0]![1].config).toEqual({ size: "large", token: "t-1" });
  });

  it("takes over a default that changed in between for a setting it does not show", async () => {
    browse([FETCH_ENTRY]);
    installable();
    const sized = (size: string): PlanPreview => ({
      ...CONTAINER_PLAN,
      config_schema: { type: "object", properties: { size: { type: "string", default: size } } },
      plan_hash: size,
    });
    vi.spyOn(api, "getMarketPlan")
      .mockResolvedValueOnce(sized("small"))
      .mockResolvedValue(sized("large"));
    const install = vi
      .spyOn(api, "installMarketEntry")
      .mockRejectedValueOnce(new ApiError("/x", 409, { detail: "changed", code: "plan_changed" }))
      .mockResolvedValue(INSTALLED_FETCH);
    vi.spyOn(api, "issueMarketConsent")
      .mockResolvedValueOnce({ token: "a", expires_at: 9999999999, preview: sized("small") })
      .mockResolvedValue({ token: "b", expires_at: 9999999999, preview: sized("large") });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    expect(await screen.findByText(/changed since you opened it/i)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));
    await waitFor(() => expect(install).toHaveBeenCalledTimes(2));
    expect(install.mock.calls[1]![1].config).toEqual({ size: "large" });
  });

  it("loads the plan again when it could not be loaded", async () => {
    browse([FETCH_ENTRY]);
    const plan = vi.spyOn(api, "getMarketPlan").mockRejectedValueOnce(new ApiError("/x", 502, { detail: "registry away" }));
    plan.mockResolvedValue(CONTAINER_PLAN);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("registry away");
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /install now/i })).toBeEnabled());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("installs without the key of a service left out again (B10)", async () => {
    browse([FETCH_ENTRY]);
    installable({
      ...CONTAINER_PLAN,
      config_schema: {
        type: "object",
        properties: {
          services: {
            type: "string",
            title: "Services",
            format: "ordered-list",
            options: [
              { value: "free", title: "Free" },
              { value: "paid", title: "Paid", secret: ["paid_id", "paid_key"] },
            ],
          },
          paid_id: { type: "secret", title: "Paid id" },
          paid_key: { type: "secret", title: "Paid key" },
          extra: { type: "secret", title: "Extra key" },
        },
        required: ["services", "extra"],
      },
    });
    const install = vi.spyOn(api, "installMarketEntry").mockResolvedValue(INSTALLED_FETCH);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Install" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Free" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Paid" }));
    fireEvent.change(screen.getByLabelText(/paid id/i), { target: { value: "sk-id" } });
    fireEvent.change(screen.getByLabelText(/paid key/i), { target: { value: "sk-key" } });
    fireEvent.change(screen.getByLabelText(/extra key/i), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Paid" }));
    fireEvent.click(screen.getByRole("button", { name: /install now/i }));

    await waitFor(() => expect(install).toHaveBeenCalled());
    expect(install.mock.calls[0]![1].config).toEqual({ services: "free", extra: "x" });
  });

  it("deletes nothing when the kept data is from another removal, and reads it again (M5)", async () => {
    installed();
    const row = { addon_key: "palaia-finance", entry_id: "palaia.finance", name: "Finance", removed_at: 1_766_000_000 };
    const kept = vi
      .spyOn(api, "listKeptAddonData")
      .mockResolvedValue([{ ...row, removal_id: "first" }]);
    const remove = vi
      .spyOn(api, "deleteKeptAddonData")
      .mockRejectedValue(new ApiError("/x", 409, { detail: "This data changed since." }));

    mount("/add-ons");
    fireEvent.click(await screen.findByRole("button", { name: "Delete the data of Finance" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete the data of Finance for good?" });
    kept.mockResolvedValue([{ ...row, removal_id: "second" }]);
    const reads = kept.mock.calls.length;
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete data" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith("palaia-finance", "first"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(kept.mock.calls.length).toBeGreaterThan(reads));

    // Asked anew, the dialog is about the removal listed now.
    remove.mockResolvedValue(undefined);
    fireEvent.click(await screen.findByRole("button", { name: "Delete the data of Finance" }));
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete data" }),
    );
    await waitFor(() => expect(remove).toHaveBeenLastCalledWith("palaia-finance", "second"));
  });

  it("closes an old remove dialog when the add-on was installed anew (M5)", async () => {
    const list = installed({ ...INSTALLED_FETCH, update_available: false });
    const uninstall = vi
      .spyOn(api, "uninstallAddon")
      .mockRejectedValue(new ApiError("/x", 409, { detail: "Installed again since." }));

    mount("/add-ons");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Fetch" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    list.mockResolvedValue([
      { ...INSTALLED_FETCH, update_available: false, installed_at: 1_800_000_000 },
    ]);
    const reads = list.mock.calls.length;
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove with its data" }));

    await waitFor(() =>
      expect(uninstall).toHaveBeenCalledWith("palaia-fetch", 1_700_000_000, true),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThan(reads));
  });

  it("lists a tool added by hand that a listed add-on hides, and removes it (M8)", async () => {
    const manual: MarketEntry = {
      ...MANUAL_SECRET_ENTRY,
      id: FETCH_ENTRY.id,
      name: "My Fetch",
    };
    browse([]);
    const search = vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY],
      hidden: [{ entry: manual, hidden_by: "Fetch", revision: "r1" }],
      stale: false,
      notes: {},
    });
    const remove = vi.spyOn(api, "removeManualMarketEntry").mockResolvedValue(undefined);

    mount();
    const section = await screen.findByTestId("hidden-entries");
    expect(section).toHaveTextContent("My Fetch");
    expect(section).toHaveTextContent("https://tracker.example.com/mcp");
    fireEvent.click(within(section).getByRole("button", { name: "Remove My Fetch" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove My Fetch?" });
    search.mockResolvedValue({ entries: [FETCH_ENTRY], hidden: [], stale: false, notes: {} });
    fireEvent.click(within(dialog).getAllByRole("button").at(-1)!);

    await waitFor(() => expect(remove).toHaveBeenCalledWith("palaia.fetch", "r1"));
    await waitFor(() => expect(screen.queryByTestId("hidden-entries")).toBeNull());
  });

  /** Browse with one tool added by hand, offered like any other. */
  function offered(install: InstalledAddon[] = []) {
    const listed: MarketEntry = { ...MANUAL_SECRET_ENTRY, revision: "r1" };
    browse([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue(install);
    const search = vi.spyOn(api, "searchMarket").mockResolvedValue({
      entries: [FETCH_ENTRY, listed],
      stale: false,
      notes: {},
    });
    return { listed, search };
  }

  it("removes an offered tool added by hand after asking, also with its panel open (issue 1286)", async () => {
    const { listed, search } = offered();
    installable();
    const remove = vi.spyOn(api, "removeManualMarketEntry").mockResolvedValue(undefined);

    mount(`/add-ons?install=${listed.id}`);
    const button = await screen.findByRole("button", { name: `Remove ${listed.name}` });
    // Only what the owner added can be removed from the list.
    expect(screen.queryByRole("button", { name: "Remove Fetch" })).toBeNull();
    fireEvent.click(button);
    const dialog = await screen.findByRole("dialog", { name: `Remove ${listed.name}?` });
    expect(dialog).toHaveTextContent("An add-on you installed from it stays installed.");
    expect(remove).not.toHaveBeenCalled();
    search.mockResolvedValue({ entries: [FETCH_ENTRY], stale: false, notes: {} });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove entry" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith(listed.id, "r1"));
    await waitFor(() => expect(screen.queryByText(listed.name)).toBeNull());
    expect(screen.getByText("Fetch")).toBeInTheDocument();
  });

  it("offers it next to Manage when the tool is installed, and uninstalls nothing", async () => {
    const { listed } = offered([{ ...INSTALLED_FETCH, entry_id: MANUAL_SECRET_ENTRY.id }]);
    const remove = vi.spyOn(api, "removeManualMarketEntry").mockResolvedValue(undefined);
    const uninstall = vi.spyOn(api, "uninstallAddon").mockResolvedValue(undefined);

    mount();
    await screen.findByRole("button", { name: "Manage" });
    fireEvent.click(screen.getByRole("button", { name: `Remove ${listed.name}` }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove entry" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith(listed.id, "r1"));
    expect(uninstall).not.toHaveBeenCalled();
  });

  it("reads the list again when the entry is another one by now", async () => {
    const { listed, search } = offered();
    vi.spyOn(api, "removeManualMarketEntry").mockRejectedValue(
      new ApiError("/x", 409, { detail: "Not the one you were shown." }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: `Remove ${listed.name}` }));
    search.mockResolvedValue({
      entries: [{ ...listed, name: "Another tracker", revision: "r2" }],
      stale: false,
      notes: {},
    });
    fireEvent.click(await screen.findByRole("button", { name: "Remove entry" }));
    expect(await screen.findByRole("button", { name: "Remove Another tracker" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  const UPDATE = {
    token: "tok-1",
    expires_at: 0,
    preview: {
      ...CONTAINER_PLAN,
      image: `ghcr.io/palaia/addon-fetch:1.1.0@sha256:${"a".repeat(64)}`,
    },
  };

  it("keeps the update dialog when the new preview fails too, and asks again (M9)", async () => {
    installed(INSTALLED_FETCH);
    const consent = vi
      .spyOn(api, "issueMarketConsent")
      .mockResolvedValueOnce(UPDATE)
      .mockRejectedValueOnce(new ApiError("/x", 502, { detail: "catalog away" }));
    const update = vi
      .spyOn(api, "updateInstalledAddon")
      .mockRejectedValueOnce(new ApiError("/x", 502, { detail: "image pull failed" }));

    mount("/add-ons");
    fireEvent.click(await screen.findByRole("button", { name: /^update$/i }));
    const dialog = await screen.findByRole("dialog", { name: "Update Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Update add-on" }));

    expect(await within(dialog).findByTestId("update-preview-error")).toHaveTextContent("catalog away");
    expect(within(dialog).getByText(/image pull failed/)).toBeInTheDocument();
    // The consent is used up: the button gets a new preview, it does not update.
    consent.mockResolvedValue({ ...UPDATE, token: "tok-2" });
    update.mockResolvedValue(INSTALLED_FETCH);
    fireEvent.click(within(dialog).getByRole("button", { name: "Check again" }));
    const again = await within(dialog).findByRole("button", { name: "Update add-on" });
    await waitFor(() => expect(again).toBeEnabled());
    expect(within(dialog).queryByTestId("update-preview-error")).toBeNull();
    expect(update).toHaveBeenCalledTimes(1);
    fireEvent.click(again);
    await waitFor(() => expect(update).toHaveBeenLastCalledWith("palaia-fetch", "tok-2"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
