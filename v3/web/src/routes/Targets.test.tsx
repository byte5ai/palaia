import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { TargetConfig, TargetInfo, TargetTestResult } from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { Automations } from "./Automations";

function mount() {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/automations?view=targets"]}>
        <Automations />
      </MemoryRouter>
    </ToastProvider>,
  );
}

const CAPABILITIES = { kind: "claude_routine", can_reply: false, retry: "uncertain", new_run_per_call: true } as const;

function info(target: TargetConfig, missing: string[] = []): TargetInfo {
  return {
    target,
    capabilities: { ...CAPABILITIES, kind: target.kind },
    missing_secrets: missing,
  };
}

const ROUTINE: TargetConfig = {
  kind: "claude_routine",
  name: "triage",
  label: "Triage routine",
  enabled: true,
  max_calls_per_hour: 5,
  routine_id: "trig_abc123",
  token_secret: "target-triage-token",
};

const HTTP: TargetConfig = {
  kind: "http",
  name: "zap",
  label: null,
  enabled: false,
  max_calls_per_hour: 20,
  method: "POST",
  url: "https://example.com/hook",
  url_secret: null,
  headers: [],
  body_template: "{}",
  content_type: "application/json",
  private_network: false,
  retry: true,
  timeout_seconds: 15,
};

function ok(target: TargetConfig): TargetInfo {
  return info(target);
}

function openDialog(kind: string) {
  fireEvent.click(screen.getByRole("button", { name: "Add agent target" }));
  const dialog = screen.getByRole("dialog", { name: "Add an agent target" });
  fireEvent.change(within(dialog).getByLabelText("What kind of agent"), { target: { value: kind } });
  return dialog;
}

function type(dialog: HTMLElement, label: RegExp | string, value: string) {
  fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
}

function save(dialog: HTMLElement) {
  fireEvent.click(within(dialog).getByRole("button", { name: "Add agent target" }));
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Agent targets tab (issue 1103)", () => {
  it("lists targets in plain words, with their limit and a missing-secret warning", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([
      info(ROUTINE, ["target-triage-token"]),
      ok(HTTP),
    ]);

    mount();

    expect(await screen.findByText("Triage routine")).toBeInTheDocument();
    expect(screen.getByText(/Claude routine · Up to 5 calls per hour/)).toBeInTheDocument();
    expect(screen.getByText(/Web service · Up to 20 calls per hour/)).toBeInTheDocument();
    const warning = screen.getByText("A stored secret is missing").closest(".callout")!;
    expect(warning).toHaveTextContent("target-triage-token");
    expect(warning).toHaveTextContent("type the value again");
    expect(screen.getByRole("switch", { name: "Triage routine" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "zap" })).not.toBeChecked();
  });

  it("says what is wrong with a target loaded from a file it is not valid in (issue 1196)", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([
      { ...ok(HTTP), problem: "palaia can fill the body's placeholders only for JSON." },
      ok(ROUTINE),
    ]);

    mount();

    const warning = (await screen.findByText("This target is not valid as it is saved")).closest(".callout")!;
    expect(warning).toHaveTextContent("only for JSON");
    expect(warning).toHaveTextContent("save it again");
    expect(screen.getAllByText("This target is not valid as it is saved")).toHaveLength(1);
  });

  it("turns a target on and off", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(HTTP)]);
    const toggle = vi.spyOn(api, "setTargetEnabled").mockResolvedValue(ok(HTTP));

    mount();
    fireEvent.click(await screen.findByRole("switch", { name: "zap" }));

    await waitFor(() => expect(toggle).toHaveBeenCalledWith("zap", true));
  });

  it("says plainly when agent targets are turned off on this server", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockRejectedValue(new ApiError("/api/targets", 404, undefined));

    mount();

    expect(await screen.findByText("Agent targets are turned off on this palaia")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add agent target" })).not.toBeInTheDocument();
  });

  it("creates a Claude routine: the token goes to the secret store first and is never shown", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    const list = vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const create = vi.spyOn(api, "createTarget").mockResolvedValue(ok(ROUTINE));

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("claude_routine");
    expect(dialog).toHaveTextContent("Every call starts a new session of the routine");
    expect(dialog).toHaveTextContent("saved prompt must tell it to act on the forwarded text");
    expect(dialog).toHaveTextContent("only when the call certainly did not arrive");
    type(dialog, /^Name$/, "triage");
    type(dialog, /^Routine$/, "trig_abc123");
    const token = within(dialog).getByLabelText("Routine token") as HTMLInputElement;
    expect(token.type).toBe("password");
    fireEvent.change(token, { target: { value: "sk-routine-secret" } });
    // The secret's name is pre-filled from the target's name, and editable.
    expect(within(dialog).getByLabelText("Stored under the name")).toHaveValue("target-triage-token");
    // The list as it is when saving, then as it is after.
    list.mockResolvedValue([ok(ROUTINE)]);
    list.mockResolvedValueOnce([]);
    save(dialog);

    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(store).toHaveBeenCalledWith("target-triage-token", "sk-routine-secret");
    expect(store.mock.invocationCallOrder[0]).toBeLessThan(create.mock.invocationCallOrder[0]!);
    expect(create).toHaveBeenCalledWith({
      kind: "claude_routine",
      name: "triage",
      label: null,
      enabled: true,
      max_calls_per_hour: 20,
      routine_id: "trig_abc123",
      token_secret: "target-triage-token",
    });
    // The value is not in the request for the target, and not on the page.
    expect(JSON.stringify(create.mock.calls)).not.toContain("sk-routine-secret");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(document.body.innerHTML).not.toContain("sk-routine-secret");
  });

  it("creates a Managed Agent with a fixed session", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const create = vi.spyOn(api, "createTarget").mockResolvedValue(ok(ROUTINE));

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("claude_managed_agent");
    expect(within(dialog).queryByLabelText("Session")).not.toBeInTheDocument();
    type(dialog, /^Name$/, "support-agent");
    type(dialog, /^Anthropic API key$/, "sk-ant-key");
    type(dialog, /^Agent$/, "agent_011");
    type(dialog, /^Agent version/, "3");
    type(dialog, /^Environment$/, "env_022");
    type(dialog, /^Sessions$/, "fixed");
    type(dialog, /^Session$/, "sesn_033");
    type(dialog, /^Wait for the answer/, "120");
    save(dialog);

    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(store).toHaveBeenCalledWith("target-support-agent-key", "sk-ant-key");
    expect(create).toHaveBeenCalledWith({
      kind: "claude_managed_agent",
      name: "support-agent",
      label: null,
      enabled: true,
      max_calls_per_hour: 20,
      api_key_secret: "target-support-agent-key",
      agent_id: "agent_011",
      agent_version: 3,
      environment_id: "env_022",
      session: "fixed",
      session_id: "sesn_033",
      reply_timeout_seconds: 120,
    });
  });

  it("creates a ChatGPT workspace agent", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const create = vi.spyOn(api, "createTarget").mockResolvedValue(ok(ROUTINE));

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("chatgpt_workspace_agent");
    expect(dialog).toHaveTextContent("palaia retries safely");
    type(dialog, /^Name$/, "gpt");
    type(dialog, /^Display name/, "Sales agent");
    type(dialog, /^Agent trigger$/, "agtch_77");
    type(dialog, /^Trigger token$/, "tok-gpt");
    type(dialog, /^Most calls per hour$/, "7");
    save(dialog);

    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(store).toHaveBeenCalledWith("target-gpt-token", "tok-gpt");
    expect(create).toHaveBeenCalledWith({
      kind: "chatgpt_workspace_agent",
      name: "gpt",
      label: "Sales agent",
      enabled: true,
      max_calls_per_hour: 7,
      trigger_id: "agtch_77",
      token_secret: "target-gpt-token",
      conversation: "per_conversation",
      conversation_key: null,
    });
  });

  it("creates a web service with a secret header and a secret address", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const create = vi.spyOn(api, "createTarget").mockResolvedValue(ok(HTTP));

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("http");
    expect(dialog).toHaveTextContent("Switch retries off if the service would act twice");
    type(dialog, /^Name$/, "zap");
    type(dialog, /^Address$/, "https://example.com/hook");
    fireEvent.click(within(dialog).getByRole("button", { name: "Add a header" }));
    type(dialog, "Header name", "Authorization");
    type(dialog, "Value is", "secret");
    type(dialog, /^Text before the secret/, "Bearer ");
    type(dialog, "Secret value", "tok-http");
    save(dialog);

    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(store).toHaveBeenCalledWith("target-zap-header-1", "tok-http");
    expect(create).toHaveBeenCalledWith({
      kind: "http",
      name: "zap",
      label: null,
      enabled: true,
      max_calls_per_hour: 20,
      method: "POST",
      url: "https://example.com/hook",
      url_secret: null,
      headers: [{ name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " }],
      body_template: '{"text": "{{text}}", "source": "{{source}}", "id": "{{id}}", "untrusted": true}',
      content_type: "application/json",
      private_network: false,
      retry: true,
      timeout_seconds: 15,
    });
    expect(JSON.stringify(create.mock.calls)).not.toContain("tok-http");
  });

  it("stores a secret address under its own name and sends no body for a fetch-only call", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const create = vi.spyOn(api, "createTarget").mockResolvedValue(ok(HTTP));

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("http");
    type(dialog, /^Name$/, "ping");
    fireEvent.click(within(dialog).getByText("The address itself is a secret"));
    type(dialog, /^Secret address$/, "https://example.com/hook?key=abc");
    type(dialog, /^How to send$/, "GET");
    save(dialog);

    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(store).toHaveBeenCalledWith("target-ping-address", "https://example.com/hook?key=abc");
    const sent = create.mock.calls[0]![0] as Extract<TargetConfig, { kind: "http" }>;
    expect(sent).toMatchObject({
      method: "GET",
      url: null,
      url_secret: "target-ping-address",
      body_template: "",
    });
  });

  it("refuses a missing token before anything is stored or created", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    const store = vi.spyOn(api, "storeSecret");
    const create = vi.spyOn(api, "createTarget");

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("claude_routine");
    type(dialog, /^Name$/, "triage");
    type(dialog, /^Routine$/, "trig_abc123");
    save(dialog);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Type the value for: Routine token.",
    );
    expect(store).not.toHaveBeenCalled();
    expect(create).not.toHaveBeenCalled();
  });

  it("shows the hub's reason when it refuses the target", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    vi.spyOn(api, "storeSecret").mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    // The hub's 422 for a target is one sentence that never repeats the input.
    vi.spyOn(api, "createTarget").mockRejectedValue(
      new ApiError("/api/targets", 422, {
        detail: "that is not a routine id. Fix: paste the routine's id (trig_...).",
      }),
    );

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("claude_routine");
    type(dialog, /^Name$/, "triage");
    type(dialog, /^Routine$/, "oops");
    type(dialog, /^Routine token$/, "t");
    save(dialog);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("that is not a routine id.");
  });

  it("without dashboard sign-in: says why adding a target needs it and offers to turn it on", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    vi.spyOn(api, "storeSecret").mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    vi.spyOn(api, "createTarget").mockRejectedValue(
      new ApiError("/api/targets", 403, { detail: "only for a signed-in owner" }),
    );
    vi.spyOn(api, "mode").mockResolvedValue({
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
    });
    vi.spyOn(api, "setupStatus").mockRejectedValue(new Error("not needed"));
    vi.spyOn(api, "ownerAccount").mockResolvedValue({ configured: true });

    mount();
    await screen.findByText("No agent targets yet");
    const dialog = openDialog("claude_routine");
    type(dialog, /^Name$/, "triage");
    type(dialog, /^Routine$/, "trig_abc123");
    type(dialog, /^Routine token$/, "t");
    save(dialog);

    const blocked = await within(dialog).findByTestId("targets-need-sign-in");
    expect(blocked).toHaveTextContent("Adding or changing a target needs dashboard sign-in");
    expect(await within(dialog).findByRole("button", { name: "Turn on dashboard sign-in" })).toBeInTheDocument();
  });

  it("edits a target and keeps the stored token unless a new one is typed", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(ROUTINE)]);
    const store = vi.spyOn(api, "storeSecret");
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(ROUTINE));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit triage" });
    // The name cannot change; the stored value is not shown.
    expect(within(dialog).getByLabelText(/^Name$/)).toBeDisabled();
    expect(within(dialog).queryByLabelText("What kind of agent")).not.toBeInTheDocument();
    const token = within(dialog).getByLabelText("Routine token");
    expect(token).toHaveValue("");
    expect(token).toHaveAttribute("placeholder", "A value is stored. Leave empty to keep it.");
    type(dialog, /^Most calls per hour$/, "9");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    expect(store).not.toHaveBeenCalled();
    expect(replace).toHaveBeenCalledWith("triage", { ...ROUTINE, max_calls_per_hour: 9 });
  });

  it("keeps a plain header plain when a target comes back from the hub (issue 1160)", async () => {
    // The hub answers `secret: null` for a plain header and `value: null`
    // for a secret one.
    const fromHub = {
      ...HTTP,
      headers: [
        { name: "X-Team", value: "ops", secret: null, prefix: "" },
        { name: "Authorization", value: null, secret: "target-zap-header-1", prefix: "Bearer " },
      ],
    } as unknown as TargetConfig;
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(fromHub)]);
    const store = vi.spyOn(api, "storeSecret");
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(fromHub));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    expect(store).not.toHaveBeenCalled();
    const sent = replace.mock.calls[0]![1] as { headers: unknown[] };
    expect(sent.headers).toEqual([
      { name: "X-Team", value: "ops" },
      { name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " },
    ]);
  });

  it("gives a new secret header a name no other header uses (issue 1160)", async () => {
    // Two secret headers were saved; then the first was removed, so the one
    // left is the second's secret, "header-2".
    const saved: TargetConfig = {
      ...HTTP,
      headers: [{ name: "X-Second", secret: "target-zap-header-2" }],
    };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(saved)]);
    vi.spyOn(api, "storeSecret").mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(saved));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add a header" }));
    const names = within(dialog).getAllByLabelText("Header name");
    fireEvent.change(names[1]!, { target: { value: "X-New" } });
    const kinds = within(dialog).getAllByLabelText("Value is");
    fireEvent.change(kinds[1]!, { target: { value: "secret" } });
    const values = within(dialog).getAllByLabelText("Secret value");
    fireEvent.change(values[1]!, { target: { value: "tok-new" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    const sent = replace.mock.calls[0]![1] as { headers: { name: string; secret?: string }[] };
    const [second, added] = sent.headers;
    expect(second).toEqual({ name: "X-Second", secret: "target-zap-header-2" });
    expect(added!.name).toBe("X-New");
    expect(added!.secret).toBeTruthy();
    expect(added!.secret).not.toBe("target-zap-header-2");
  });

  it("asks for the token again when the stored one is missing", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([info(ROUTINE, ["target-triage-token"])]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(ROUTINE));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit triage" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Type the value for");
    expect(replace).not.toHaveBeenCalled();

    type(dialog, /^Routine token$/, "fresh");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(replace).toHaveBeenCalled());
    // The target names that secret, so the new value is a new version.
    const [stored, value] = store.mock.calls[0]!;
    expect(stored).toMatch(/^target-triage-token-v[0-9a-z]{6}$/);
    expect(value).toBe("fresh");
    expect(replace).toHaveBeenCalledWith("triage", { ...ROUTINE, token_secret: stored });
  });

  it("stores a new key as a new version and switches to it with the target (issue 1158)", async () => {
    const zap: TargetConfig = {
      ...HTTP,
      headers: [{ name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " }],
    };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(zap)]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const drop = vi.spyOn(api, "deleteUnusedSecret").mockResolvedValue(undefined);
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(zap));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    type(dialog, /^Address$/, "https://new.example.com/hook");
    type(dialog, "Secret value", "tok-new");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    // The secret the old address uses is never overwritten.
    expect(store.mock.calls.map(([name]) => name)).not.toContain("target-zap-header-1");
    const [version, value] = store.mock.calls[0]!;
    expect(version).toMatch(/^target-zap-header-1-v[0-9a-z]{6}$/);
    expect(value).toBe("tok-new");
    expect(store.mock.invocationCallOrder[0]).toBeLessThan(replace.mock.invocationCallOrder[0]!);
    const sent = replace.mock.calls[0]![1] as { url: string; headers: unknown[] };
    expect(sent.url).toBe("https://new.example.com/hook");
    expect(sent.headers).toEqual([{ name: "Authorization", secret: version, prefix: "Bearer " }]);
    // Once the hub took the new configuration, the old key goes.
    await waitFor(() => expect(drop).toHaveBeenCalledWith("target-zap-header-1"));
  });

  it.each([
    ["the longest name", "k".repeat(128), "k".repeat(120)],
    ["the longest name with an earlier version", `${"k".repeat(120)}-vabc123`, "k".repeat(120)],
  ])("gives a new key a name the store takes: %s", async (_what, held, stem) => {
    const target: TargetConfig = { ...ROUTINE, token_secret: held };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(target)]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(target));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit triage" });
    type(dialog, "Routine token", "fresh");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    const name = store.mock.calls[0]![0];
    expect(name).toMatch(new RegExp(`^${stem}-v[0-9a-z]{6}$`));
    expect(name).not.toBe(held);
    expect(name.length).toBeLessThanOrEqual(128);
  });

  it("leaves the old key and the old address as they were when the hub refuses the change (issue 1158)", async () => {
    const zap: TargetConfig = {
      ...HTTP,
      headers: [{ name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " }],
    };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(zap)]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const drop = vi.spyOn(api, "deleteUnusedSecret").mockResolvedValue(undefined);
    vi.spyOn(api, "replaceTarget").mockRejectedValue(
      new ApiError("/api/targets/zap", 422, {
        detail: "the address carries a user name, a password or a token",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    type(dialog, /^Address$/, "https://user:pw@new.example.com/hook");
    type(dialog, "Secret value", "tok-new");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("password or a token");
    expect(store.mock.calls.map(([name]) => name)).not.toContain("target-zap-header-1");
    // The version stored for the refused change is removed again; the key
    // the old address uses stays.
    const [version] = store.mock.calls[0]!;
    expect(drop).toHaveBeenCalledWith(version);
    expect(drop).not.toHaveBeenCalledWith("target-zap-header-1");
  });

  it("does not overwrite another target's key when its name is taken (issue 1158)", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(ROUTINE)]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const drop = vi.spyOn(api, "deleteUnusedSecret").mockResolvedValue(undefined);
    vi.spyOn(api, "createTarget").mockRejectedValue(
      new ApiError("/api/targets", 400, {
        detail: "a target named 'triage' already exists. Fix: pick another name.",
      }),
    );

    mount();
    await screen.findByText("Triage routine");
    const dialog = openDialog("claude_routine");
    type(dialog, /^Name$/, "triage");
    type(dialog, /^Routine$/, "trig_other");
    type(dialog, "Routine token", "sk-someone-else");
    save(dialog);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("already exists");
    expect(store.mock.calls.map(([name]) => name)).not.toContain("target-triage-token");
    const [version] = store.mock.calls[0]!;
    expect(drop).toHaveBeenCalledWith(version);
  });

  it("keeps the new key when the hub's answer to the change is lost", async () => {
    // The hub took the target with its new secret reference, but the answer
    // never arrived: the new version may be the one the target uses now.
    const zap: TargetConfig = {
      ...HTTP,
      headers: [{ name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " }],
    };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(zap)]);
    const store = vi
      .spyOn(api, "storeSecret")
      .mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const drop = vi.spyOn(api, "deleteSecret").mockResolvedValue(undefined);
    const dropUnused = vi
      .spyOn(api, "deleteUnusedSecret")
      .mockRejectedValue(new ApiError("/api/secrets/x", 409, { detail: "still used by agent target 'zap'" }));
    vi.spyOn(api, "replaceTarget").mockRejectedValue(new TypeError("Failed to fetch"));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    type(dialog, "Secret value", "tok-new");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    expect(await within(dialog).findByRole("alert")).toBeInTheDocument();
    const [version] = store.mock.calls[0]!;
    // Never removed blindly: only the hub, which knows whether the target
    // now names it, may remove it.
    expect(drop).not.toHaveBeenCalled();
    expect(dropUnused).toHaveBeenCalledWith(version);
  });

  it("leaves an old key to the hub's check of every user, not only the other targets", async () => {
    // A connected external server shares the target's secret; the
    // dashboard cannot see that, so it must not delete the old key itself.
    const zap: TargetConfig = {
      ...HTTP,
      headers: [{ name: "Authorization", secret: "target-zap-header-1", prefix: "Bearer " }],
    };
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(zap)]);
    vi.spyOn(api, "storeSecret").mockResolvedValue({ name: "x", created_at: 1, updated_at: 1 });
    const drop = vi.spyOn(api, "deleteSecret").mockResolvedValue(undefined);
    const dropUnused = vi
      .spyOn(api, "deleteUnusedSecret")
      .mockRejectedValue(
        new ApiError("/api/secrets/target-zap-header-1", 409, { detail: "still used by external server 'zap-mcp'" }),
      );
    const replace = vi.spyOn(api, "replaceTarget").mockResolvedValue(ok(zap));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog", { name: "Edit zap" });
    type(dialog, "Secret value", "tok-new");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(replace).toHaveBeenCalled());
    await waitFor(() => expect(dropUnused).toHaveBeenCalledWith("target-zap-header-1"));
    expect(drop).not.toHaveBeenCalled();
    // The hub's refusal to remove a shared key is no failed save.
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Edit zap" })).not.toBeInTheDocument());
  });

  it("tests a target and shows the result, the link and the answer", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(ROUTINE)]);
    const result: TargetTestResult = {
      ok: true,
      detail: "The routine started a session.",
      target: "triage",
      kind: "claude_routine",
      link: "https://claude.ai/code/session_1",
      reply: "Done, nothing to do.",
      retryable: false,
      limited: false,
    };
    const test = vi.spyOn(api, "testTarget").mockResolvedValue(result);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Test it" }));

    const shown = (await screen.findByText("It worked.")).closest<HTMLElement>("[role=status]")!;
    expect(test).toHaveBeenCalledWith("triage");
    expect(shown).toHaveTextContent("It worked.");
    expect(shown).toHaveTextContent("The routine started a session.");
    expect(shown).toHaveTextContent("Done, nothing to do.");
    expect(within(shown).getByRole("link", { name: "Open it" })).toHaveAttribute(
      "href",
      "https://claude.ai/code/session_1",
    );
  });

  it("shows a failed test in words, and never links a non-web address", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listTargets").mockResolvedValue([ok(ROUTINE)]);
    vi.spyOn(api, "testTarget").mockResolvedValue({
      ok: false,
      detail: "The token was refused.",
      target: "triage",
      kind: "claude_routine",
      link: "javascript:alert(1)",
      reply: null,
      retryable: false,
      limited: false,
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Test it" }));

    const shown = (await screen.findByText("It did not work.")).closest<HTMLElement>("[role=status]")!;
    expect(shown).toHaveTextContent("It did not work.");
    expect(shown).toHaveTextContent("The token was refused.");
    expect(within(shown).queryByRole("link")).not.toBeInTheDocument();
  });

  it("deletes after confirming, and shows who still uses a target when it is refused", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    const list = vi.spyOn(api, "listTargets").mockResolvedValue([ok(ROUTINE)]);
    const remove = vi
      .spyOn(api, "deleteTarget")
      .mockRejectedValue(
        new ApiError("/api/targets/triage", 409, {
          detail: "target 'triage' is still used by: automation 'notify'.",
        }),
      );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(remove).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog", { name: "Delete Triage routine?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete agent target" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "still used by: automation 'notify'.",
    );
    expect(remove).toHaveBeenCalledWith("triage");

    remove.mockResolvedValue(undefined);
    list.mockResolvedValue([]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete agent target" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("No agent targets yet")).toBeInTheDocument();
  });
});
