/**
 * Settings › Network route (SPEC-709, issue 1242) against a fake hub: the
 * form loads and saves the server-wide route, the proxy and exit-node
 * fields and the overrides; the two secrets are write-only; the fields
 * follow the routes in use; every verification state has its words; the
 * route's state is followed while a proxy or exit node is in use and the
 * page is visible; "Check now"; the hub's refusals in its own words; every
 * language; no serious accessibility finding.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type {
  NetworkComponentStatus,
  NetworkSettings,
  NetworkStatus,
} from "../../lib/api/client";
import { LOCALES, messagesFor } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { NetworkRoute, STATUS_POLL_MS } from "./NetworkRoute";
import { networkRouteMessages } from "./NetworkRoute.messages";

const t = messagesFor(networkRouteMessages, "en");

function settings(overrides: Partial<NetworkSettings> = {}): NetworkSettings {
  return {
    route: "direct",
    proxy_url: null,
    proxy_username: null,
    proxy_password_set: false,
    tailscale_exit_node: null,
    tailscale_auth_key_set: false,
    proxy_password_asked: false,
    tailscale_auth_key_asked: false,
    revision: "r1",
    components: [
      { id: "hub", kind: "hub", name: "palaia", override: "default", effective: "direct", installed: true },
      {
        id: "aitool:claude",
        kind: "aitool",
        name: "Claude Code CLI",
        override: "default",
        effective: "direct",
        installed: true,
      },
      {
        id: "aitool:grok",
        kind: "aitool",
        name: "Grok CLI",
        override: "default",
        effective: "direct",
        installed: false,
      },
      {
        id: "addon:browser",
        kind: "addon",
        name: "Browser",
        override: "default",
        effective: "direct",
        installed: true,
      },
    ],
    ...overrides,
  };
}

/** The settings with `route` server-wide and the components' effective
 * route derived from it and their overrides. */
function withRoute(
  base: NetworkSettings,
  route: NetworkSettings["route"],
  overrides: Record<string, NetworkSettings["route"]> = {},
): NetworkSettings {
  return {
    ...base,
    route,
    components: base.components.map((c) => ({
      ...c,
      override: overrides[c.id] ?? "default",
      effective: overrides[c.id] ?? route,
    })),
  };
}

function status(overrides: Partial<NetworkStatus> = {}): NetworkStatus {
  return {
    gateway: { state: "off", detail: null },
    routes: {
      proxy: null,
      tailscale: null,
      direct: { address: "198.51.100.4", checked_at: new Date(Date.now() - 5 * 60_000).toISOString() },
    },
    components: [],
    ...overrides,
  };
}

interface Call {
  method: string;
  path: string;
  query: string;
  body: unknown;
}

function json(body: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
  );
}

function fakeHub(initial: NetworkSettings, initialStatus: NetworkStatus = status()) {
  const state = {
    settings: initial,
    status: initialStatus,
    checked: null as NetworkStatus | null,
    refuse: null as { status: number; detail: unknown } | null,
    failLoad: false,
    secrets: new Set<string>([
      ...(initial.proxy_password_set ? ["network-proxy-password"] : []),
      ...(initial.tailscale_auth_key_set ? ["network-tailscale-auth-key"] : []),
    ]),
  };
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://palaia.local:8420");
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path: url.pathname, query: url.search, body });
      const current = () => ({
        ...state.settings,
        proxy_password_set: state.secrets.has("network-proxy-password"),
        tailscale_auth_key_set: state.secrets.has("network-tailscale-auth-key"),
      });
      switch (`${method} ${url.pathname}`) {
        case "GET /api/network":
          if (state.failLoad) return json({ detail: "palaia is starting." }, 503);
          return json(current());
        case "PUT /api/network": {
          // Like the hub: a refused change stores nothing, not even a new credential.
          if (body.revision !== state.settings.revision) return json({ detail: "stale" }, 409);
          if (state.refuse) return json({ detail: state.refuse.detail }, state.refuse.status);
          if (body.no_proxy_password) state.secrets.delete("network-proxy-password");
          if (body.no_tailscale_auth_key) state.secrets.delete("network-tailscale-auth-key");
          if (body.proxy_password) state.secrets.add("network-proxy-password");
          if (body.tailscale_auth_key) state.secrets.add("network-tailscale-auth-key");
          const next = withRoute(state.settings, body.route, body.overrides);
          state.settings = {
            ...next,
            revision: `${state.settings.revision}+`,
            proxy_password_asked:
              state.settings.proxy_password_asked && !body.proxy_password && !body.no_proxy_password,
            tailscale_auth_key_asked:
              state.settings.tailscale_auth_key_asked &&
              !body.tailscale_auth_key &&
              !body.no_tailscale_auth_key,
            proxy_url: body.proxy_url,
            proxy_username: body.proxy_username,
            tailscale_exit_node: body.tailscale_exit_node,
          };
          return json(current());
        }
        case "GET /api/network/status":
          return json(state.status);
        case "POST /api/network/check":
          return json(state.checked ?? state.status);
        default:
          if (url.pathname.startsWith("/api/secrets/")) {
            const name = url.pathname.split("/").pop() as string;
            if (method === "PUT") {
              state.secrets.add(name);
              return json({ name, created_at: 1, updated_at: 1 });
            }
            if (method === "DELETE") {
              // The two belong to an address: only with the current revision,
              // which changes with them.
              if (url.searchParams.get("revision") !== state.settings.revision) {
                return json({ detail: "The network route was changed." }, 409);
              }
              state.secrets.delete(name);
              state.settings = { ...state.settings, revision: `${state.settings.revision}-` };
              return Promise.resolve(new Response(null, { status: 204 }));
            }
          }
          return json({ detail: "not in this fake" }, 404);
      }
    }),
  );
  return { state, calls };
}

function renderPage(locale?: (typeof LOCALES)[number]) {
  const page = (
    <MemoryRouter initialEntries={["/settings/network"]}>
      <ToastProvider>
        <NetworkRoute />
      </ToastProvider>
    </MemoryRouter>
  );
  return render(locale ? <LocaleProvider locale={locale}>{page}</LocaleProvider> : page);
}

async function loaded() {
  return screen.findByRole("radiogroup", { name: t.serverWideTitle });
}

function statusGets(calls: Call[]) {
  return calls.filter((c) => c.method === "GET" && c.path === "/api/network/status").length;
}

function setVisibility(value: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => value });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("Settings › Network route", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    // Back to jsdom's own value.
    delete (document as { visibilityState?: unknown }).visibilityState;
  });

  it("loads the saved route, lists the components and hides the route fields while all is direct", async () => {
    fakeHub(settings());
    renderPage();
    const group = within(await loaded());
    expect(group.getByRole("radio", { name: new RegExp(t.routeDirectName) })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(group.getByRole("radio", { name: new RegExp(t.routeProxyName) })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    expect(screen.queryByLabelText(t.proxyUrlLabel)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(t.exitNodeLabel)).not.toBeInTheDocument();

    const table = screen.getByRole("table", { name: t.componentsCaption });
    expect(within(table).getByRole("rowheader", { name: new RegExp(t.hubDescription) })).toHaveTextContent(
      /^palaia/,
    );
    expect(within(table).getByText("Claude Code CLI")).toBeInTheDocument();
    expect(within(table).getByText("Browser")).toBeInTheDocument();
    // An AI tool that isn't installed and keeps no route of its own is not a row.
    expect(within(table).queryByText("Grok CLI")).not.toBeInTheDocument();
    expect(screen.getByText(t.hiddenToolsNote)).toBeInTheDocument();
    expect(screen.getByLabelText(t.overrideLabel("Browser"))).toHaveValue("default");
    expect(screen.getByText(t.allDirect)).toBeInTheDocument();
    expect(
      within(screen.getByTestId("route-summary")).getByText(t.leavesThrough("198.51.100.4"), {
        exact: false,
      }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("route-summary")).getByText(t.checkedAgo("5 min ago"), { exact: false }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.docsLink })).toHaveAttribute(
      "href",
      "https://palaia.byte5.ai/docs/network-route/",
    );
  });

  it("shows the proxy fields once the proxy is in use server-wide, and the exit node's once one component uses it", async () => {
    fakeHub(settings());
    renderPage();
    const group = within(await loaded());
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeProxyName) }));
    expect(screen.getByLabelText(t.proxyUrlLabel)).toBeInTheDocument();
    expect(screen.getByLabelText(new RegExp(t.proxyUsernameLabel))).toBeInTheDocument();
    expect(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`))).toHaveAttribute(
      "type",
      "password",
    );
    expect(screen.queryByLabelText(t.exitNodeLabel)).not.toBeInTheDocument();
    // A component without a choice of its own follows, and its row names the route.
    expect(screen.getByLabelText(t.overrideLabel("Browser"))).toHaveDisplayValue(t.overrideDefault);
    expect(
      within(screen.getByRole("row", { name: /Browser/ })).getByText(t.inEffect(t.shortProxy)),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), {
      target: { value: "tailscale" },
    });
    expect(screen.getByLabelText(t.exitNodeLabel)).toBeInTheDocument();
    expect(screen.getByLabelText(new RegExp(`^${t.authKeyLabel}`))).toHaveAttribute("type", "password");
    // Not saved yet: the row says so instead of an old verification.
    const row = screen.getByRole("row", { name: /Browser/ });
    expect(within(row).getByText(t.pendingSave)).toBeInTheDocument();
    expect(within(row).getByText(t.inEffect(t.shortTailscale))).toBeInTheDocument();

    // Back to direct everywhere: both sets of fields go.
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
    fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), {
      target: { value: "default" },
    });
    expect(screen.queryByLabelText(t.proxyUrlLabel)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(t.exitNodeLabel)).not.toBeInTheDocument();
  });

  it("saves the route, the fields, only the overrides that differ and new secrets in one change", async () => {
    const { calls } = fakeHub(settings());
    renderPage();
    const group = within(await loaded());
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeProxyName) }));
    fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), {
      target: { value: "  socks5://proxy.example.net:1080 " },
    });
    fireEvent.change(screen.getByLabelText(new RegExp(t.proxyUsernameLabel)), {
      target: { value: "palaia" },
    });
    fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
      target: { value: "pw-very-secret" },
    });
    fireEvent.change(screen.getByLabelText(t.overrideLabel("Claude Code CLI")), {
      target: { value: "tailscale" },
    });
    fireEvent.change(screen.getByLabelText(t.exitNodeLabel), { target: { value: "home-router" } });
    fireEvent.change(screen.getByLabelText(new RegExp(`^${t.authKeyLabel}`)), {
      target: { value: "tskey-auth-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: t.save }));

    expect(await screen.findByText(t.saved)).toBeInTheDocument();
    const writes = calls.filter((c) => c.method !== "GET");
    expect(writes.map((c) => `${c.method} ${c.path}`)).toEqual(["PUT /api/network"]);
    expect(writes[0].body).toEqual({
      revision: "r1",
      no_proxy_password: false,
      no_tailscale_auth_key: false,
      route: "proxy",
      proxy_url: "socks5://proxy.example.net:1080",
      proxy_username: "palaia",
      tailscale_exit_node: "home-router",
      overrides: { "aitool:claude": "tailscale" },
      proxy_password: "pw-very-secret",
      tailscale_auth_key: "tskey-auth-secret",
    });

    // The secrets are gone from the page; only "saved" remains.
    await waitFor(() =>
      expect(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`))).toHaveValue(""),
    );
    expect(screen.getByLabelText(new RegExp(`^${t.authKeyLabel}`))).toHaveValue("");
    expect(screen.getAllByText(t.secretSaved)).toHaveLength(2);
    expect(document.body.innerHTML).not.toContain("pw-very-secret");
    expect(document.body.innerHTML).not.toContain("tskey-auth-secret");
    // After a save the route's state is read again.
    expect(statusGets(calls)).toBeGreaterThanOrEqual(2);
  });

  it("sends no secret when none was typed, and nulls for empty fields", async () => {
    const { calls } = fakeHub(
      withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"),
    );
    renderPage();
    await loaded();
    fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    await screen.findByText(t.saved);
    const writes = calls.filter((c) => c.method !== "GET");
    expect(writes.map((c) => `${c.method} ${c.path}`)).toEqual(["PUT /api/network"]);
    expect(writes[0].body).toEqual({
      revision: "r1",
      no_proxy_password: false,
      no_tailscale_auth_key: false,
      route: "proxy",
      proxy_url: null,
      proxy_username: null,
      tailscale_exit_node: null,
      overrides: {},
    });
  });

  describe("a new address and the credential saved for the old one", () => {
    const stored = () =>
      withRoute(
        settings({
          proxy_url: "http://a.example.net:3128",
          proxy_username: "palaia",
          proxy_password_set: true,
          tailscale_exit_node: "home-router",
          tailscale_auth_key_set: true,
        }),
        "proxy",
        { "addon:browser": "tailscale" },
      );
    const save = () => fireEvent.click(screen.getByRole("button", { name: t.save }));
    const puts = (calls: Call[]) => calls.filter((c) => c.method === "PUT");

    it.each([
      ["proxy address", t.proxyUrlLabel, "http://b.example.net:3128", t.decidePassword],
      ["user name", new RegExp(t.proxyUsernameLabel), "other", t.decidePassword],
      ["exit node", t.exitNodeLabel, "office", t.decideAuthKey],
    ])("asks before it saves another %s", async (_what, label, value, question) => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
      expect(screen.getByRole("checkbox")).not.toBeChecked();
      save();
      expect(await screen.findByRole("alert")).toHaveTextContent(question);
      expect(puts(calls)).toEqual([]);
    });

    it("sends the new address with its own password", async () => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), {
        target: { value: "http://b.example.net:3128" },
      });
      fireEvent.click(screen.getByRole("checkbox", { name: t.noPassword }));
      // A typed password takes the tick back: one answer, not both.
      fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
        target: { value: "password-b" },
      });
      expect(screen.getByRole("checkbox", { name: t.noPassword })).not.toBeChecked();
      save();
      await screen.findByText(t.saved);
      const body = puts(calls)[0].body as Record<string, unknown>;
      expect(body).toMatchObject({ proxy_url: "http://b.example.net:3128", proxy_password: "password-b" });
      expect(body.no_proxy_password).toBe(false);
      expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    });

    it("sends an explicit no for each of the two", async () => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), {
        target: { value: "http://b.example.net:3128" },
      });
      fireEvent.change(screen.getByLabelText(t.exitNodeLabel), { target: { value: "office" } });
      fireEvent.click(screen.getByRole("checkbox", { name: t.noPassword }));
      fireEvent.click(screen.getByRole("checkbox", { name: t.noAuthKey }));
      save();
      await screen.findByText(t.saved);
      expect(puts(calls)[0].body).toMatchObject({ no_proxy_password: true, no_tailscale_auth_key: true });
      expect(screen.getAllByText(t.secretNotSet)).toHaveLength(2);
    });

    /** rc24 review 2, finding 2: what is typed belongs to the address on
     * screen, so nothing typed for B is ever sent with A. */
    it.each([
      ["a saved password", true],
      ["no saved password", false],
    ])("never sends B's password with A, typed over %s", async (_what, isStored) => {
      const { calls } = fakeHub({ ...stored(), proxy_password_set: isStored });
      renderPage();
      const group = within(await loaded());
      const field = () => screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`));
      const url = () => screen.getByLabelText(t.proxyUrlLabel);
      fireEvent.change(url(), { target: { value: "http://b.example.net:3128" } });
      fireEvent.change(field(), { target: { value: "password-of-b" } });
      fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), { target: { value: "default" } });
      if (isStored) {
        // The card stays while a saved password is asked about: back to A in it.
        fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
        fireEvent.change(url(), { target: { value: "http://a.example.net:3128" } });
        expect(screen.queryByLabelText(t.proxyUrlLabel)).not.toBeInTheDocument();
      } else {
        fireEvent.change(url(), { target: { value: "http://a.example.net:3128" } });
        expect(field()).toHaveValue("");
        fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
      }
      save();
      await screen.findByText(t.saved);
      const body = puts(calls)[0].body as Record<string, unknown>;
      expect(body.proxy_url).toBe("http://a.example.net:3128");
      expect(body).not.toHaveProperty("proxy_password");
      expect(body.no_proxy_password).toBe(false);
    });

    it("never sends another exit node's key with the first one", async () => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      const node = () => screen.getByLabelText(t.exitNodeLabel);
      fireEvent.change(node(), { target: { value: "office" } });
      fireEvent.change(screen.getByLabelText(new RegExp(`^${t.authKeyLabel}`)), {
        target: { value: "key-of-office" },
      });
      fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), { target: { value: "default" } });
      fireEvent.change(node(), { target: { value: "home-router" } });
      expect(screen.queryByLabelText(t.exitNodeLabel)).not.toBeInTheDocument();
      save();
      await screen.findByText(t.saved);
      const body = puts(calls)[0].body as Record<string, unknown>;
      expect(body.tailscale_exit_node).toBe("home-router");
      expect(body).not.toHaveProperty("tailscale_auth_key");
      expect(body.no_tailscale_auth_key).toBe(false);
    });

    it.each([
      ["proxy address", t.proxyUrlLabel, "http://b.example.net:3128", "http://c.example.net:3128", t.noPassword, t.proxyPasswordLabel],
      ["user name", new RegExp(t.proxyUsernameLabel), "other", "third", t.noPassword, t.proxyPasswordLabel],
      ["exit node", t.exitNodeLabel, "office", "cabin", t.noAuthKey, t.authKeyLabel],
    ])("asks again for every other %s", async (_what, label, first, second, without, secret) => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      const typed = () => screen.getByLabelText(new RegExp(`^${secret}`));
      fireEvent.change(screen.getByLabelText(label), { target: { value: first } });
      fireEvent.click(screen.getByRole("checkbox", { name: without }));
      fireEvent.change(screen.getByLabelText(label), { target: { value: second } });
      expect(screen.getByRole("checkbox", { name: without })).not.toBeChecked();
      fireEvent.change(typed(), { target: { value: "of-the-second" } });
      fireEvent.change(screen.getByLabelText(label), { target: { value: first } });
      expect(typed()).toHaveValue("");
      save();
      await screen.findByRole("alert");
      expect(puts(calls)).toEqual([]);
    });

    it("sends nothing of what was typed in a card that isn't shown", async () => {
      const { calls } = fakeHub(withRoute(settings({ proxy_url: "http://a.example.net:3128" }), "proxy"));
      renderPage();
      const group = within(await loaded());
      fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), {
        target: { value: "http://b.example.net:3128" },
      });
      fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
        target: { value: "password-of-b" },
      });
      fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
      expect(screen.queryByLabelText(t.proxyUrlLabel)).not.toBeInTheDocument();
      save();
      await screen.findByText(t.saved);
      const body = puts(calls)[0].body as Record<string, unknown>;
      expect(body).not.toHaveProperty("proxy_password");
      expect(body.proxy_url).toBe("http://a.example.net:3128");
    });

    it("keeps asking when the route itself is no longer used, and stops once the address is back", async () => {
      const { calls } = fakeHub(stored());
      renderPage();
      const group = within(await loaded());
      const url = screen.getByLabelText(t.proxyUrlLabel);
      fireEvent.change(url, { target: { value: "http://b.example.net:3128" } });
      fireEvent.click(screen.getByRole("checkbox", { name: t.noPassword }));
      fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
      expect(screen.getByRole("checkbox", { name: t.noPassword })).toBeChecked();
      fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), {
        target: { value: "http://a.example.net:3128" },
      });
      expect(screen.queryByLabelText(t.proxyUrlLabel)).not.toBeInTheDocument();
      save();
      await screen.findByText(t.saved);
      const body = puts(calls)[0].body as Record<string, unknown>;
      expect(body.no_proxy_password).toBe(false);
    });

    it("asks nothing for a change of one component's route", async () => {
      const { calls } = fakeHub(stored());
      renderPage();
      await loaded();
      fireEvent.change(screen.getByLabelText(t.overrideLabel("Claude Code CLI")), {
        target: { value: "direct" },
      });
      expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
      save();
      await screen.findByText(t.saved);
      expect(puts(calls)[0].body).toEqual({
        revision: "r1",
        no_proxy_password: false,
        no_tailscale_auth_key: false,
        route: "proxy",
        proxy_url: "http://a.example.net:3128",
        proxy_username: "palaia",
        tailscale_exit_node: "home-router",
        overrides: { "aitool:claude": "direct", "addon:browser": "tailscale" },
      });
    });
  });

  it("reloads a form that is older than somebody else's change and says so", async () => {
    const hub = fakeHub(withRoute(settings({ proxy_url: "http://a.example.net:3128" }), "proxy"));
    renderPage();
    await loaded();
    hub.state.settings = {
      ...hub.state.settings,
      proxy_url: "http://b.example.net:3128",
      revision: "r2",
    };
    fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), { target: { value: "direct" } });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.staleTitle);
    expect(alert).toHaveTextContent(t.staleText);
    expect(screen.getByLabelText(t.proxyUrlLabel)).toHaveValue("http://b.example.net:3128");
    expect(screen.getByLabelText(t.overrideLabel("Browser"))).toHaveValue("default");
    expect(hub.state.settings.proxy_url).toBe("http://b.example.net:3128");

    // From here the same change goes through.
    fireEvent.change(screen.getByLabelText(t.overrideLabel("Browser")), { target: { value: "direct" } });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    await screen.findByText(t.saved);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a stored secret only as saved and removes it after a confirm", async () => {
    const { calls } = fakeHub(
      withRoute(
        settings({ proxy_url: "http://proxy.lan:3128", proxy_password_set: true }),
        "proxy",
      ),
    );
    renderPage();
    await loaded();
    const field = screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`));
    expect(field).toHaveValue("");
    expect(screen.getByText(t.proxyPasswordHintSet)).toBeInTheDocument();
    expect(screen.getByText(t.secretSaved)).toBeInTheDocument();

    // Something being edited survives the removal.
    fireEvent.change(screen.getByLabelText(new RegExp(t.proxyUsernameLabel)), {
      target: { value: "still-here" },
    });
    fireEvent.click(screen.getByRole("button", { name: t.removePassword }));
    const dialog = await screen.findByRole("dialog", { name: t.removePasswordTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.remove }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/secrets/network-proxy-password")).toBe(
      true,
    );
    expect(await screen.findByText(t.secretNotSet)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: t.removePassword })).not.toBeInTheDocument();
    expect(screen.getByLabelText(new RegExp(t.proxyUsernameLabel))).toHaveValue("still-here");
  });

  it("removes only the password the dialog was opened for", async () => {
    // rc24 review 2, finding 1: the dialog shows A; meanwhile another tab
    // set B with its password.
    const hub = fakeHub(
      withRoute(settings({ proxy_url: "http://a.example.net:3128", proxy_password_set: true }), "proxy"),
    );
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: t.removePassword }));
    const dialog = await screen.findByRole("dialog", { name: t.removePasswordTitle });
    hub.state.settings = { ...hub.state.settings, proxy_url: "http://b.example.net:3128", revision: "r2" };
    fireEvent.click(within(dialog).getByRole("button", { name: t.remove }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.staleTitle);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(hub.calls.find((c) => c.method === "DELETE")?.query).toBe("?revision=r1");
    expect(hub.state.secrets.has("network-proxy-password")).toBe(true);
    expect(screen.getByLabelText(t.proxyUrlLabel)).toHaveValue("http://b.example.net:3128");
  });

  it.each([
    ["saves after a removal in the same form", false],
    ["refuses that save when somebody changed the route in between", true],
  ])("%s", async (_what, changed) => {
    const hub = fakeHub(
      withRoute(settings({ proxy_url: "http://a.example.net:3128", proxy_password_set: true }), "proxy"),
    );
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: t.removePassword }));
    const dialog = await screen.findByRole("dialog", { name: t.removePasswordTitle });
    if (changed) {
      const answer = vi.mocked(fetch).getMockImplementation()!;
      vi.mocked(fetch).mockImplementationOnce(async (input, init) => {
        const removed = await answer(input, init);
        hub.state.settings = { ...hub.state.settings, proxy_url: "http://b.example.net:3128", revision: "r9" };
        return removed;
      });
    }
    fireEvent.click(within(dialog).getByRole("button", { name: t.remove }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    if (changed) {
      expect(await screen.findByRole("alert")).toHaveTextContent(t.staleTitle);
      expect(hub.state.settings.proxy_url).toBe("http://b.example.net:3128");
    } else {
      await screen.findByText(t.saved);
    }
  });

  describe("a credential of an earlier version palaia can't tell the address of", () => {
    const asked = () =>
      settings({
        proxy_url: "http://a.example.net:3128",
        proxy_password_asked: true,
        tailscale_exit_node: "home-router",
        tailscale_auth_key_asked: true,
      });

    it("asks for it, whatever the route, and doesn't hold up another change", async () => {
      const { calls } = fakeHub(asked());
      renderPage();
      await loaded();
      expect(screen.getByText(t.askedPasswordText)).toBeInTheDocument();
      expect(screen.getByText(t.askedAuthKeyText)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: t.save }));
      await screen.findByText(t.saved);
      expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({
        no_proxy_password: false,
        no_tailscale_auth_key: false,
      });
      expect(screen.getByText(t.askedPasswordText)).toBeInTheDocument();
    });

    it("stops asking once a new one or none is chosen", async () => {
      const { calls } = fakeHub(asked());
      renderPage();
      await loaded();
      fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
        target: { value: "password-of-a" },
      });
      fireEvent.click(screen.getByRole("checkbox", { name: t.withoutAuthKey }));
      fireEvent.click(screen.getByRole("button", { name: t.save }));
      await screen.findByText(t.saved);
      expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({
        proxy_password: "password-of-a",
        no_proxy_password: false,
        no_tailscale_auth_key: true,
      });
      expect(screen.queryByText(t.askedPasswordText)).not.toBeInTheDocument();
      expect(screen.queryByText(t.askedAuthKeyText)).not.toBeInTheDocument();
    });
  });

  it("removes the Tailscale auth key the same way", async () => {
    const { calls } = fakeHub(
      withRoute(
        settings({ tailscale_exit_node: "home-router", tailscale_auth_key_set: true }),
        "tailscale",
      ),
    );
    renderPage();
    await loaded();
    expect(screen.getByText(t.authKeyHintSet)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: t.removeAuthKey }));
    const dialog = await screen.findByRole("dialog", { name: t.removeAuthKeyTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.remove }));
    await waitFor(() =>
      expect(
        calls.some((c) => c.method === "DELETE" && c.path === "/api/secrets/network-tailscale-auth-key"),
      ).toBe(true),
    );
    expect(await screen.findByText(t.authKeyHintUnset)).toBeInTheDocument();
  });

  it("shows the hub's refusal in its own words and keeps the form", async () => {
    const hub = fakeHub(settings());
    hub.state.refuse = { status: 422, detail: "The proxy route needs a proxy address (proxy_url)." };
    renderPage();
    const group = within(await loaded());
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeProxyName) }));
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.saveFailed);
    expect(alert).toHaveTextContent("The proxy route needs a proxy address (proxy_url).");
    expect(group.getByRole("radio", { name: new RegExp(t.routeProxyName) })).toHaveAttribute(
      "aria-checked",
      "true",
    );
  });

  it("stores a new proxy password only together with an address the hub accepts", async () => {
    // Switching from proxy A to proxy B: if the hub refuses B's address, B's
    // password must not end up stored for A.
    const hub = fakeHub(
      withRoute(settings({ proxy_url: "http://proxy-a.lan:3128", proxy_password_set: true }), "proxy"),
    );
    hub.state.refuse = { status: 422, detail: "The proxy address needs a port (proxy_url)." };
    renderPage();
    await loaded();
    fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), { target: { value: "http://proxy-b.lan" } });
    fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
      target: { value: "pw-of-b" },
    });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The proxy address needs a port (proxy_url).");
    expect(hub.calls.filter((c) => c.path.startsWith("/api/secrets/"))).toEqual([]);
    // Nothing was stored, so the typed password stays with its address; the
    // corrected address is another one and asks for its own.
    expect(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`))).toHaveValue("pw-of-b");

    hub.state.refuse = null;
    fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), { target: { value: "http://proxy-b.lan:3128" } });
    expect(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`))).toHaveValue("");
    fireEvent.change(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`)), {
      target: { value: "pw-of-b" },
    });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    await screen.findByText(t.saved);
    const puts = hub.calls.filter((c) => c.method === "PUT");
    expect(puts.map((c) => c.path)).toEqual(["/api/network", "/api/network"]);
    expect(puts[1].body).toMatchObject({ proxy_url: "http://proxy-b.lan:3128", proxy_password: "pw-of-b" });
    await waitFor(() =>
      expect(screen.getByLabelText(new RegExp(`^${t.proxyPasswordLabel}`))).toHaveValue(""),
    );
  });

  it("says when the settings can't be loaded, with Try again", async () => {
    const hub = fakeHub(settings());
    hub.state.failLoad = true;
    renderPage();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.loadFailed);
    expect(alert).toHaveTextContent("palaia is starting.");
    hub.state.failLoad = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await loaded()).toBeInTheDocument();
  });

  it.each<[NetworkComponentStatus["state"], Partial<NetworkComponentStatus>, string[]]>([
    ["ok", { address: "203.0.113.7" }, [t.stateOk, t.leavesThrough("203.0.113.7")]],
    ["failing", { detail: "The proxy refused the sign-in." }, [t.stateFailing, "The proxy refused the sign-in."]],
    ["unverified", {}, [t.stateUnverified]],
    [
      "ignores",
      { detail: "It ran 3 times without a connection through the route." },
      [t.stateIgnores, "It ran 3 times without a connection through the route."],
    ],
    ["ignores", {}, [t.stateIgnores, t.ignoresHint]],
    ["not_enforced", {}, [t.stateNotEnforced, t.notEnforcedHint]],
    ["no_traffic", {}, [t.stateNoTraffic]],
  ])("words the verification state %s", async (state, extra, texts) => {
    const now = new Date().toISOString();
    fakeHub(
      withRoute(settings({ proxy_url: "socks5://proxy.example.net:1080" }), "proxy"),
      status({
        gateway: { state: "running", detail: null },
        components: [
          {
            id: "addon:browser",
            effective: "proxy",
            state,
            address: null,
            detail: null,
            checked_at: now,
            last_used_at: null,
            enforced: true,
            ...extra,
          },
        ],
      }),
    );
    renderPage();
    await loaded();
    const row = await screen.findByRole("row", { name: /Browser/ });
    for (const text of texts) {
      expect(await within(row).findByText(text)).toBeInTheDocument();
    }
    expect(within(row).getByText(t.inEffect(t.shortProxy))).toBeInTheDocument();
  });

  it("tells a component's last traffic through the route", async () => {
    fakeHub(
      withRoute(settings({ proxy_url: "socks5://proxy.example.net:1080" }), "proxy"),
      status({
        components: [
          {
            id: "addon:browser",
            effective: "proxy",
            state: "ok",
            address: null,
            detail: null,
            checked_at: new Date().toISOString(),
            last_used_at: new Date(Date.now() - 2 * 60_000).toISOString(),
            enforced: true,
          },
        ],
      }),
    );
    renderPage();
    const row = await screen.findByRole("row", { name: /Browser/ });
    expect(await within(row).findByText(t.lastTraffic("2 min ago"))).toBeInTheDocument();
  });

  it("lists an AI tool that isn't installed while it keeps a route of its own", async () => {
    fakeHub(withRoute(settings(), "direct", { "aitool:grok": "proxy" }));
    renderPage();
    await loaded();
    const row = screen.getByRole("row", { name: /Grok CLI/ });
    expect(within(row).getByText(t.notInstalled)).toBeInTheDocument();
    expect(screen.getByLabelText(t.overrideLabel("Grok CLI"))).toHaveValue("proxy");
  });

  it("sums up each route in use with its state, address and reason", async () => {
    fakeHub(
      withRoute(
        settings({ proxy_url: "socks5://proxy.example.net:1080", tailscale_exit_node: "home-router" }),
        "proxy",
        { "addon:browser": "tailscale" },
      ),
      status({
        gateway: { state: "running", detail: null },
        routes: {
          proxy: {
            state: "reachable",
            target: "proxy socks5://proxy.example.net:1080",
            detail: null,
            address: "203.0.113.7",
            checked_at: new Date().toISOString(),
            last_ok_at: new Date().toISOString(),
            last_error_at: null,
          },
          tailscale: {
            state: "unreachable",
            target: "exit node home-router",
            detail: "The exit node is offline.",
            address: null,
            checked_at: new Date().toISOString(),
            last_ok_at: null,
            last_error_at: new Date().toISOString(),
          },
          direct: { address: null },
        },
      }),
    );
    renderPage();
    await loaded();
    const summary = screen.getByTestId("route-summary");
    expect(await within(summary).findByText(t.proxyTarget("socks5://proxy.example.net:1080"))).toBeInTheDocument();
    expect(within(summary).getByText(t.stateReachable)).toBeInTheDocument();
    expect(within(summary).getByText(t.leavesThrough("203.0.113.7"), { exact: false })).toBeInTheDocument();
    expect(within(summary).getByText(t.exitNodeTarget("home-router"))).toBeInTheDocument();
    expect(within(summary).getByText(t.stateUnreachable)).toBeInTheDocument();
    expect(within(summary).getByText("The exit node is offline.", { exact: false })).toBeInTheDocument();
    // Nothing uses this server's own connection here.
    expect(within(summary).queryByText(t.routeDirectName)).not.toBeInTheDocument();
    expect(screen.queryByText(t.allDirect)).not.toBeInTheDocument();
    // A screen reader hears the states.
    const live = screen
      .getAllByRole("status")
      .find((node) => node.textContent?.includes(t.stateUnreachable));
    expect(live?.textContent).toBe(
      `${t.proxyTarget("socks5://proxy.example.net:1080")}: ${t.stateReachable}. ${t.exitNodeTarget("home-router")}: ${t.stateUnreachable}`,
    );
  });

  it("names a route gateway that can't start, with its reason", async () => {
    fakeHub(
      withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"),
      status({ gateway: { state: "unavailable", detail: "Docker refused to start the container." } }),
    );
    renderPage();
    expect(await screen.findByText(t.gatewayUnavailable)).toBeInTheDocument();
    expect(screen.getByText("Docker refused to start the container.")).toBeInTheDocument();
  });

  it("renders the hub's texts as plain text, never as markup", async () => {
    fakeHub(
      withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"),
      status({
        routes: {
          proxy: {
            state: "unreachable",
            target: "proxy",
            detail: "<img src=x onerror=alert(1)>",
            address: null,
            checked_at: null,
            last_ok_at: null,
            last_error_at: null,
          },
          tailscale: null,
          direct: { address: null },
        },
      }),
    );
    renderPage();
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("checks now on request and shows the fresh answer", async () => {
    const hub = fakeHub(withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"));
    hub.state.checked = status({
      routes: {
        proxy: {
          state: "reachable",
          target: "proxy http://proxy.lan:3128",
          detail: null,
          address: "192.0.2.55",
          checked_at: new Date().toISOString(),
          last_ok_at: new Date().toISOString(),
          last_error_at: null,
        },
        tailscale: null,
        direct: { address: null },
      },
    });
    renderPage();
    await loaded();
    const summary = screen.getByTestId("route-summary");
    expect(await within(summary).findByText(t.stateNotChecked)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: t.checkNow }));
    expect(
      await within(summary).findByText(t.leavesThrough("192.0.2.55"), { exact: false }),
    ).toBeInTheDocument();
    expect(within(summary).getByText(t.stateReachable)).toBeInTheDocument();
    expect(hub.calls.filter((c) => c.method === "POST" && c.path === "/api/network/check")).toHaveLength(1);
  });

  it("says when the check fails", async () => {
    const hub = fakeHub(withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"));
    renderPage();
    await loaded();
    vi.mocked(fetch).mockImplementationOnce(() => json({ detail: "The route isn't running." }, 409));
    fireEvent.click(screen.getByRole("button", { name: t.checkNow }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.checkFailed);
    expect(alert).toHaveTextContent("The route isn't running.");
    expect(hub.calls.length).toBeGreaterThan(0);
  });

  it("follows the route's state every 10 s while a proxy is in use and stops while the page is hidden", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { calls } = fakeHub(withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"));
    renderPage();
    await loaded();
    await waitFor(() => expect(statusGets(calls)).toBe(1));

    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS + 50));
    expect(statusGets(calls)).toBe(2);
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS));
    expect(statusGets(calls)).toBe(3);

    act(() => setVisibility("hidden"));
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS * 3));
    expect(statusGets(calls)).toBe(3);

    // Visible again: asks at once, then keeps the pace.
    act(() => setVisibility("visible"));
    await waitFor(() => expect(statusGets(calls)).toBe(4));
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS + 50));
    expect(statusGets(calls)).toBe(5);
  });

  it("does not poll while everything is direct, and stops once a save makes it so", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { calls } = fakeHub(settings());
    renderPage();
    const group = within(await loaded());
    await waitFor(() => expect(statusGets(calls)).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS * 3));
    expect(statusGets(calls)).toBe(1);

    // Save the proxy: following starts.
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeProxyName) }));
    fireEvent.change(screen.getByLabelText(t.proxyUrlLabel), { target: { value: "http://proxy.lan:3128" } });
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    await screen.findByText(t.saved);
    await waitFor(() => expect(statusGets(calls)).toBe(2));
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS + 50));
    expect(statusGets(calls)).toBe(3);

    // Back to direct: following stops.
    fireEvent.click(group.getByRole("radio", { name: new RegExp(t.routeDirectName) }));
    fireEvent.click(screen.getByRole("button", { name: t.save }));
    await waitFor(() => expect(statusGets(calls)).toBe(4));
    await act(() => vi.advanceTimersByTimeAsync(STATUS_POLL_MS * 3));
    expect(statusGets(calls)).toBe(4);
  });

  it("has every text in all five languages", () => {
    const english = Object.keys(networkRouteMessages.byLocale.en).sort();
    for (const locale of LOCALES) {
      expect(Object.keys(networkRouteMessages.byLocale[locale]).sort(), locale).toEqual(english);
    }
  });

  it.each(LOCALES)("is written out in %s", async (locale) => {
    const tl = messagesFor(networkRouteMessages, locale);
    fakeHub(
      withRoute(
        settings({ proxy_url: "http://proxy.lan:3128", tailscale_exit_node: "home-router" }),
        "proxy",
        { "addon:browser": "tailscale" },
      ),
    );
    renderPage(locale);
    expect(await screen.findByRole("radiogroup", { name: tl.serverWideTitle })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: tl.title })).toBeInTheDocument();
    expect(screen.getByLabelText(tl.proxyUrlLabel)).toBeInTheDocument();
    expect(screen.getByLabelText(tl.exitNodeLabel)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tl.save })).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("undefined");
  });

  it("has no serious accessibility finding with every section on screen", async () => {
    fakeHub(
      withRoute(
        settings({
          proxy_url: "http://proxy.lan:3128",
          proxy_password_set: true,
          tailscale_exit_node: "home-router",
        }),
        "proxy",
        { "addon:browser": "tailscale" },
      ),
    );
    renderPage();
    await loaded();
    const results = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
    const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`)).toEqual([]);
  });

  it("reaches every control with the keyboard: the routes are radios, the overrides are selects", async () => {
    fakeHub(withRoute(settings({ proxy_url: "http://proxy.lan:3128" }), "proxy"));
    renderPage();
    await loaded();
    for (const radio of screen.getAllByRole("radio")) expect(radio.tagName).toBe("BUTTON");
    for (const select of screen.getAllByRole("combobox")) {
      expect(select.tagName).toBe("SELECT");
      expect(select).toHaveAccessibleName();
    }
    for (const input of document.querySelectorAll("input")) {
      expect(input).toHaveAccessibleName();
    }
  });
});
