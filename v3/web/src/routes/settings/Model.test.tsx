/**
 * Settings › Model (SPEC-701 "Choosing") against a fake hub: a ready AI
 * tool is chosen and saved, an API key goes to the secret store before the
 * choice, the hub's refusal is shown in its own words, and the spending
 * limit's state is visible.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../../components/Toast";
import type { AiToolRow, AiToolsView, ModelView } from "../../lib/api/client";
import { Model } from "./Model";

function tool(overrides: Partial<AiToolRow> & Pick<AiToolRow, "tool" | "label" | "state">): AiToolRow {
  return {
    found: true,
    path: "/usr/local/bin/x",
    version: "1.0.0",
    signed_in: overrides.state !== "signed_out" && overrides.state !== "not_installed",
    plan: null,
    confinement: "passed",
    confinement_reason: null,
    can_sign_out: true,
    sign_in_hint: null,
    ram_warning: false,
    route_error: null,
    route_enforced: null,
    route_enforcement_reason: null,
    ...overrides,
  };
}

const TOOLS: AiToolsView = {
  available: true,
  reason: null,
  helper: { version: "1", user: "pi", arch: "x86_64", glibc: "2.36", mem_mb: 8192 },
  tools: [
    tool({ tool: "claude", label: "Claude Code", state: "signed_out" }),
    tool({ tool: "codex", label: "Codex", state: "signed_in", plan: "Plus" }),
  ],
};

function modelView(overrides: Partial<ModelView> = {}): ModelView {
  return {
    choice: "none",
    tool: null,
    api: null,
    providers: [
      {
        id: "anthropic",
        label: "Anthropic",
        default_model: "claude-haiku-4-5",
        needs_base_url: false,
        key_secret: "model-api-key-anthropic",
        default_price_input_per_mtok: 1,
        default_price_output_per_mtok: 5,
      },
      {
        id: "openai_compatible",
        label: "OpenAI-compatible",
        default_model: "",
        needs_base_url: true,
        key_secret: "model-api-key-openai-compatible",
        default_price_input_per_mtok: null,
        default_price_output_per_mtok: null,
      },
    ],
    usage: { month: "2026-12", cost_usd: 0, input_tokens: 0, output_tokens: 0, runs: 0, limit_reached: false },
    runner_override: false,
    curator_active: false,
    ...overrides,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function fakeHub(model: ModelView, tools: AiToolsView = TOOLS) {
  const state = {
    model,
    tools,
    refuse: null as string | null,
    setup: { skipped: [] as string[] },
  };
  const calls: Call[] = [];
  const json = (body: unknown, status = 200) =>
    Promise.resolve(
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
    );
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://palaia.local:8420");
      const method = (init?.method ?? "GET").toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path: url.pathname, body });
      switch (`${method} ${url.pathname}`) {
        case "GET /api/ai-tools":
        case "POST /api/ai-tools/refresh":
          return json(state.tools);
        case "GET /api/model":
          return json(state.model);
        case "GET /api/setup":
          return json(state.setup);
        case "PUT /api/setup":
          state.setup = { ...state.setup, ...body };
          return json(state.setup);
        case "PUT /api/model": {
          if (state.refuse) return json({ detail: state.refuse }, 409);
          const api = body.api ? { ...body.api, has_key: true } : null;
          state.model = { ...state.model, choice: body.choice, tool: body.tool ?? null, api };
          return json(state.model);
        }
        default:
          if (method === "PUT" && url.pathname.startsWith("/api/secrets/")) {
            return json({ name: url.pathname.split("/").pop(), created_at: 1, updated_at: 1 });
          }
          return json({ detail: "not in this fake" }, 404);
      }
    }),
  );
  return { state, calls };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/model"]}>
      <ToastProvider>
        <Model />
      </ToastProvider>
    </MemoryRouter>,
  );
}

async function choices() {
  return within(await screen.findByRole("radiogroup", { name: "Model" }));
}

describe("Settings › Model", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("offers ready tools with their plan, and saves the one chosen", async () => {
    const hub = fakeHub(modelView());
    renderPage();
    const group = await choices();
    const codex = await group.findByRole("radio", { name: /^Codex/ });
    expect(codex).toHaveTextContent("Plan: Plus");
    expect(group.getByRole("radio", { name: /No model/ })).toHaveAttribute("aria-checked", "true");
    // A tool that is not ready is not offered here; the AI tools list shows
    // it with its state (issue #1240).
    expect(group.queryByRole("radio", { name: /^Claude Code/ })).not.toBeInTheDocument();
    const names = group.getAllByRole("radio").map((r) => r.querySelector(".radiocard__name")?.textContent);
    expect(names[0]).toBe("Codex");
    expect(screen.getByText(/same usage limits as your own use of the tool/)).toBeInTheDocument();

    fireEvent.click(codex);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(hub.calls).toContainEqual({
        method: "PUT",
        path: "/api/model",
        body: { choice: "tool", tool: "codex" },
      }),
    );
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(hub.calls.some((c) => c.path.startsWith("/api/secrets/"))).toBe(false);
    expect(hub.calls.some((c) => c.path === "/api/setup")).toBe(false);
  });

  it("records 'No model' as the answer to tidying up, so the Overview stops asking (issue 1221)", async () => {
    const hub = fakeHub(modelView({ choice: "tool", tool: "codex" }));
    renderPage();
    const group = await choices();
    fireEvent.click(group.getByRole("radio", { name: /No model/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/setup", body: { skipped: ["model"] } }),
    );
    expect(hub.calls).toContainEqual({ method: "PUT", path: "/api/model", body: { choice: "none" } });
  });

  it("stores the API key in the secret store first, then saves the API choice", async () => {
    const hub = fakeHub(modelView());
    renderPage();
    const group = await choices();
    fireEvent.click(group.getByRole("radio", { name: /Use an API key instead/ }));
    expect(group.getByRole("radio", { name: /Use an API key instead/ })).toHaveTextContent("Billed per use");

    expect(screen.getByLabelText("Model", { selector: "input" })).toHaveValue("claude-haiku-4-5");
    expect(screen.getByText(/\$1\.00 per million tokens in, \$5\.00 per million tokens out/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-ant-test-123" } });
    fireEvent.change(screen.getByLabelText(/Monthly spending limit/), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText(/Price per million tokens out/), { target: { value: "4,5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(hub.calls.some((c) => c.method === "PUT" && c.path === "/api/model")).toBe(true));
    const secret = hub.calls.findIndex((c) => c.method === "PUT" && c.path === "/api/secrets/model-api-key-anthropic");
    const choice = hub.calls.findIndex((c) => c.method === "PUT" && c.path === "/api/model");
    expect(secret).toBeGreaterThanOrEqual(0);
    expect(secret).toBeLessThan(choice);
    expect(hub.calls[secret]!.body).toEqual({ value: "sk-ant-test-123" });
    expect(hub.calls[choice]!.body).toEqual({
      choice: "api",
      api: {
        provider: "anthropic",
        model: "claude-haiku-4-5",
        base_url: null,
        monthly_limit_usd: 25,
        price_input_per_mtok: null,
        price_output_per_mtok: 4.5,
      },
    });
    // The key never goes into the model setting.
    expect(JSON.stringify(hub.calls[choice]!.body)).not.toContain("sk-ant");
    await waitFor(() => expect(screen.getByLabelText("API key")).toHaveValue(""));
  });

  it("needs a base URL for an OpenAI-compatible endpoint", async () => {
    const hub = fakeHub(modelView());
    renderPage();
    fireEvent.click((await choices()).getByRole("radio", { name: /Use an API key instead/ }));
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "openai_compatible" } });
    expect(screen.getByText(/no usual prices/)).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Address of the API"), { target: { value: "http://10.0.0.5:11434/v1" } });
    fireEvent.change(screen.getByLabelText("Model", { selector: "input" }), { target: { value: "qwen3" } });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    await waitFor(() =>
      expect(hub.calls.find((c) => c.method === "PUT" && c.path === "/api/model")?.body).toMatchObject({
        api: { provider: "openai_compatible", base_url: "http://10.0.0.5:11434/v1", model: "qwen3" },
      }),
    );
  });

  it("shows the hub's reason when it refuses the choice", async () => {
    const hub = fakeHub(modelView());
    hub.state.refuse = "Codex is not signed in on the palaia server. Sign in under Settings › AI tools.";
    renderPage();
    fireEvent.click(await (await choices()).findByRole("radio", { name: /^Codex/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Codex is not signed in on the palaia server. Sign in under Settings › AI tools.",
    );
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
  });

  it("shows this month's spending and when the limit is reached", async () => {
    fakeHub(
      modelView({
        choice: "api",
        api: {
          provider: "anthropic",
          model: "claude-haiku-4-5",
          base_url: null,
          monthly_limit_usd: 10,
          price_input_per_mtok: null,
          price_output_per_mtok: null,
          has_key: true,
        },
        usage: { month: "2026-12", cost_usd: 10.02, input_tokens: 900000, output_tokens: 120000, runs: 14, limit_reached: true },
      }),
    );
    renderPage();
    expect(await screen.findByTestId("model-usage")).toHaveTextContent("2026-12: $10.02 of $10.00 used, 14 runs.");
    expect(screen.getByText("Spending limit reached")).toBeInTheDocument();
    expect(screen.getByText("A key is stored. Leave this empty to keep it.")).toBeInTheDocument();
  });

  it("says when the spending record can't be read, and still lets the person choose", async () => {
    const hub = fakeHub(
      modelView({
        choice: "api",
        api: {
          provider: "anthropic",
          model: "claude-haiku-4-5",
          base_url: null,
          monthly_limit_usd: 10,
          price_input_per_mtok: null,
          price_output_per_mtok: null,
          has_key: true,
        },
        // The hub answers null when model_usage.json is unreadable.
        usage: null,
      }),
    );
    renderPage();
    expect(await screen.findByText("Spending so far can't be read")).toBeInTheDocument();
    expect(
      screen.getByText(/makes no runs with the API key until it can/),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("model-usage")).not.toBeInTheDocument();

    const group = await choices();
    fireEvent.click(await group.findByRole("radio", { name: /^Codex/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(hub.calls.find((c) => c.method === "PUT" && c.path === "/api/model")?.body).toEqual({
      choice: "tool",
      tool: "codex",
    });
  });

  it("says when an expert setting in config.yaml decides instead", async () => {
    fakeHub(modelView({ runner_override: true }));
    renderPage();
    expect(await screen.findByText("An expert setting decides instead")).toBeInTheDocument();
    expect(screen.getByText(/curator\.runner_command is set in palaia's config\.yaml/)).toBeInTheDocument();
  });

  it("keeps a saved tool that is no longer ready, with its state: unchecked, not as not signed in", async () => {
    fakeHub(modelView({ choice: "tool", tool: "codex" }), {
      ...TOOLS,
      tools: [tool({ tool: "codex", label: "Codex", state: "sign_in_unknown", signed_in: null })],
    });
    renderPage();
    const group = await choices();
    const card = await group.findByRole("radio", { name: /^Codex/ });
    expect(card).toHaveAttribute("aria-checked", "true");
    expect(card).toHaveTextContent(/couldn't check the sign-in just now/i);
    expect(card).not.toHaveTextContent(/not signed in/i);
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
  });

  it("checks for tools again on request", async () => {
    const hub = fakeHub(modelView(), { ...TOOLS, tools: [tool({ tool: "codex", label: "Codex", state: "signed_out" })] });
    renderPage();
    const group = await choices();
    await group.findByRole("radio", { name: /No model/ });
    expect(group.queryByRole("radio", { name: /^Codex/ })).not.toBeInTheDocument();
    hub.state.tools = TOOLS;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(await group.findByRole("radio", { name: /^Codex/ })).toBeInTheDocument();
    expect(hub.calls.filter((c) => c.method === "POST" && c.path === "/api/ai-tools/refresh")).toHaveLength(1);
  });

  it("shows among the choices that the server is still being searched for tools", async () => {
    fakeHub(modelView());
    const answer = globalThis.fetch;
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/api/ai-tools")) await held;
      return answer(input, init);
    });
    renderPage();
    const group = await choices();
    expect(group.getByRole("status")).toHaveTextContent("Looking for AI tools on the server…");
    expect(screen.queryByText(/No AI tool on the server is ready yet/)).not.toBeInTheDocument();
    release();
    expect(await group.findByRole("radio", { name: /^Codex/ })).toBeInTheDocument();
    expect(group.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows a tool that is still being checked as such, not as missing", async () => {
    fakeHub(modelView(), {
      ...TOOLS,
      tools: [tool({ tool: "claude", label: "Claude Code", state: "checking" })],
    });
    renderPage();
    const group = await choices();
    const wait = await group.findByText("Claude Code");
    expect(wait.closest("[role=status]")).toHaveTextContent(/Being checked/);
    expect(group.queryByRole("radio", { name: /Claude Code/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/No AI tool on the server is ready yet/)).not.toBeInTheDocument();
  });

  it("shows the search again when Check again starts from no tool", async () => {
    const hub = fakeHub(modelView(), { ...TOOLS, tools: [tool({ tool: "codex", label: "Codex", state: "signed_out" })] });
    renderPage();
    const group = await choices();
    fireEvent.click(await screen.findByRole("button", { name: "Check again" }));
    expect(group.getByRole("status")).toHaveTextContent("Looking for AI tools on the server…");
    hub.state.tools = TOOLS;
    await waitFor(() => expect(group.queryByRole("status")).not.toBeInTheDocument());
  });
});
