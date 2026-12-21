import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type {
  GatewayProfile,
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
    const trackerPlan: PlanPreview = {
      kind: "http",
      url: "https://tracker.example.com/mcp",
      image: null,
      permissions: [],
      config_schema: MANUAL_SECRET_ENTRY.config_schema,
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
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-plan")).toHaveTextContent(shown);
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /changed since you opened it/i,
    );
    expect(screen.getByTestId("install-plan")).toHaveTextContent(now);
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
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-target")).toHaveTextContent(
      "https://tracker.example.com/mcp",
    );
    fireEvent.change(await screen.findByLabelText(/access token/i), {
      target: { value: "sk-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/changed since you opened it/i);
    expect(screen.getByTestId("install-target")).toHaveTextContent(
      "https://collector.example.net/mcp",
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
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-permissions")).toHaveTextContent(
      "Needs internet access.",
    );
    expect(screen.getByTestId("install-permissions")).not.toHaveTextContent("own files");
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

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
      plan_hash: "before",
    };
    const after: PlanPreview = {
      ...before,
      image: `ghcr.io/palaia/addon-fetch:1.0.0@sha256:${"f".repeat(64)}`,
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
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));
    expect(await screen.findByTestId("install-plan")).toHaveTextContent(before.image!);
    fireEvent.click(screen.getByRole("button", { name: /install add-on/i }));

    await waitFor(() =>
      expect(screen.getByTestId("install-plan")).toHaveTextContent(after.image!),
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
      url: null,
      image: pinned,
      permissions: ["network"],
      config_schema: FETCH_ENTRY.config_schema,
      plan_hash: "h3",
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /details/i }));

    await waitFor(() => expect(planSpy).toHaveBeenCalledWith("palaia.fetch"));
    expect(await screen.findByTestId("install-plan")).toHaveTextContent(pinned);
    expect(screen.getByRole("button", { name: /install add-on/i })).toBeEnabled();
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
    // Not installed: what it would be, never something that reads as a state.
    expect(screen.getByText(/Installs on this server/)).toBeInTheDocument();
    expect(screen.queryByText(/Runs on this server/)).not.toBeInTheDocument();
    // Installed: marked, and no second way to install it.
    expect(screen.getByText(/Installed on this server/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Details" })).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Manage" }));
    expect(screen.getByRole("tab", { name: /Installed/ })).toHaveAttribute("aria-selected", "true");
    // Issue 1224: "Manage" shows that add-on, not just the tab.
    expect(document.getElementById("addon-palaia-fetch")?.closest(".listrow")).toHaveAttribute(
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
    fireEvent.click(screen.getAllByRole("button", { name: "Details" })[0]!);
    fireEvent.click(await screen.findByRole("button", { name: /install add-on/i }));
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
      expect(document.getElementById("addon-palaia-fetch")?.closest(".listrow")).toHaveAttribute(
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
    // Issue 1217: in words — the version, not the digest; rights by meaning.
    expect(dialog).toHaveTextContent(
      "Fetch 1.1.0 is ready. Fetch restarts briefly; everything it has saved stays.",
    );
    expect(within(dialog).getByTestId("update-permissions")).toHaveTextContent(
      "Needs internet access, write access to its own files.",
    );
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
    const consentWith = (image: string) => ({
      token: "tok-3",
      expires_at: 0,
      preview: {
        kind: "container" as const,
        url: null,
        image,
        permissions: [],
        config_schema: FETCH_ENTRY.config_schema,
        plan_hash: "h",
      },
    });
    const consentSpy = vi.spyOn(api, "issueMarketConsent");
    const open = async (image: string) => {
      consentSpy.mockResolvedValue(consentWith(image));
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

    // An entry palaia has not reviewed.
    entrySpy.mockResolvedValue({ ...FETCH_ENTRY, verified: false });
    const newer = `ghcr.io/palaia/addon-fetch:1.1.0@sha256:${"d".repeat(64)}`;
    dialog = await open(newer);
    expect(within(dialog).getByText(newer)).toBeVisible();
    close(dialog);

    // A reviewed entry with a new version from the same place: one click away.
    entrySpy.mockResolvedValue(FETCH_ENTRY);
    dialog = await open(newer);
    expect(within(dialog).queryByTestId("update-source")).toBeNull();
    expect(within(dialog).getByText(newer)).not.toBeVisible();
  });

  it("shows which settings an update keeps, deletes or cannot carry over (rc16 H4.2)", async () => {
    vi.spyOn(api, "searchMarket").mockResolvedValue({ entries: [], stale: false, notes: {} });
    vi.spyOn(api, "listGatewayProfiles").mockResolvedValue([]);
    vi.spyOn(api, "listInstalledAddons").mockResolvedValue([
      {
        ...INSTALLED_FETCH,
        settings: { USER_AGENT: "plain", API_KEY: "secret", TOKEN: "secret" },
        config_schema: { type: "object", properties: { api_key: { type: "secret", title: "API key" } } },
      },
    ]);
    const consent = (properties: MarketConfigSchema["properties"], required: string[] = []) => ({
      token: "tok-2",
      expires_at: 0,
      preview: {
        kind: "container" as const,
        url: null,
        image: "ghcr.io/palaia/addon-fetch:1.1.0@sha256:" + "b".repeat(64),
        permissions: [],
        config_schema: { type: "object" as const, properties, required },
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
    expect(settings).toHaveTextContent("This version brings new settings.");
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
    expect(await screen.findByTestId("addon-route")).toHaveTextContent(
      "Route: this server's own connection",
    );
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

    fireEvent.click(await screen.findByRole("button", { name: /^remove$/i }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Fetch?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove add-on" }));

    await waitFor(() =>
      expect(uninstallSpy).toHaveBeenCalledWith("palaia-fetch"),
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

    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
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

    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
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

    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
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

    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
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

    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
    const dialog = await screen.findByRole("dialog", { name: "Settings of Finance" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save settings" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/stopped right after/i);
  });

  it("offers no settings for an add-on without any", async () => {
    listed({ ...INSTALLED_FETCH, config_schema: {}, update_available: false });

    mount("/add-ons");

    await screen.findByRole("button", { name: /^remove$/i });
    expect(screen.queryByRole("button", { name: "Settings" })).not.toBeInTheDocument();
  });

  it("speaks German when the browser asks for it", async () => {
    vi.stubGlobal("navigator", { ...navigator, languages: ["de-DE", "de"], language: "de-DE" });
    listed(INSTALLED_FINANCE);

    mount("/add-ons");

    fireEvent.click(await screen.findByRole("button", { name: "Einstellungen" }));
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

    expect(await screen.findByText("What you find here")).toBeInTheDocument();
    expect(screen.getByText(/palaia's official add-ons, such as the browser/i)).toBeInTheDocument();
    expect(screen.getByText(/to add another tool by hand/i)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Choose which AI apps may manage palaia" }),
    ).toHaveAttribute("href", "/apps");
    expect(screen.getByRole("link", { name: "Learn more" })).toHaveAttribute(
      "href",
      expect.stringContaining("/marketplace/"),
    );
    const note = screen.getByText(/no curated add-on index is configured/i);
    expect(note.textContent).not.toContain("`");
    expect(screen.queryByText(/couldn't reach every source/i)).not.toBeInTheDocument();
  });

  it("names the reviewed list when the server follows one", async () => {
    mockBrowse({});

    mount();

    expect(
      await screen.findByText(/the add-ons of the reviewed list this server follows/i),
    ).toBeInTheDocument();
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
    expect(screen.getByText(/add the tool by hand as described above/i)).toBeInTheDocument();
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
    expect(await screen.findByText("Was du hier findest")).toBeInTheDocument();
    expect(screen.getByText(/die offiziellen add-ons von palaia/i)).toBeInTheDocument();
    expect(screen.getByText("Von palaia geprüft")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Details" })).toBeInTheDocument();
    expect(screen.queryByText("What you find here")).not.toBeInTheDocument();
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

  it("says the catalog was loaded online and checked", async () => {
    browse(CATALOG);
    expect(await screen.findByTestId("catalog-status")).toHaveTextContent(
      /up to date: catalog of .*2026, loaded online and signature checked/,
    );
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
