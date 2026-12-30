import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { AgentView, AutomationInfo, CreatedHook, HookInfo, TargetInfo } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { LocaleContext, type Locale } from "../lib/i18n";
import { Automations } from "./Automations";

function mount(path = "/automations", locale: Locale = "en") {
  return render(
    <LocaleContext.Provider value={locale}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <Automations />
        </MemoryRouter>
      </ToastProvider>
    </LocaleContext.Provider>,
  );
}

const WEBHOOKS = "/automations?view=webhooks";
const NOT_MOUNTED = new ApiError("/api/automations", 404, undefined);

const ENABLED: AutomationInfo = {
  id: "a1",
  name: "notify me",
  trigger_event: "doctor.finding",
  condition: [],
  action: { kind: "notification", title_template: "x" },
  enabled: true,
  created_at: "2026-08-24T00:00:00Z",
};

const A_HOOK: HookInfo = {
  id: "h1",
  url: "https://example.com/hook",
  events: ["*"],
  enabled: true,
  created_at: "2026-08-24T00:00:00Z",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Automations (SPEC-307, issue 570)", () => {
  it("offers recipes on an empty list; one opens New automation prefilled", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listVaults").mockResolvedValue([]);

    mount();

    expect(await screen.findByText("No automations yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /notify me when palaia needs a review/i }));

    const dialog = screen.getByRole("dialog", { name: "New automation" });
    expect(within(dialog).getByDisplayValue(/notify me when palaia needs a review/i)).toBeInTheDocument();
    // The ready-made title is a sentence a person would write, not a
    // placeholder in braces.
    const title = within(dialog).getByLabelText(/^title$/i) as HTMLInputElement;
    expect(title.value).toBe("A captured note needs your review");
  });

  it("has one primary action, and creates an automation through the dialog", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listVaults").mockResolvedValue([]);
    const listSpy = vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "createAutomation").mockResolvedValue(ENABLED);

    mount();
    await screen.findByText("No automations yet");
    expect(document.querySelectorAll(".btn--primary")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "New automation" }));
    const dialog = screen.getByRole("dialog", { name: "New automation" });
    fireEvent.change(within(dialog).getByLabelText(/^name$/i), { target: { value: "notify me" } });
    listSpy.mockResolvedValue([ENABLED]);
    fireEvent.click(within(dialog).getByRole("button", { name: /create automation/i }));

    await waitFor(() => expect(api.createAutomation).toHaveBeenCalled());
    expect(await screen.findByText("notify me")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("test-fires an automation and shows the outcome in words", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([ENABLED]);
    vi.spyOn(api, "testFireAutomation").mockResolvedValue({
      id: 1,
      automation_id: "a1",
      event_id: "test-1",
      event_name: "doctor.finding",
      status: "delivered",
      attempts: 1,
      last_error: "",
      created_at: "2026-08-24T00:00:00Z",
      test: true,
    });

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /test it/i }));

    expect(await screen.findByText(/test run/i)).toHaveTextContent("Done");
  });

  it("says in the history that a run did nothing because its condition was not met (issue 1287)", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([ENABLED]);
    vi.spyOn(api, "automationDeliveries").mockResolvedValue([
      {
        id: 1,
        automation_id: "a1",
        event_id: "test-1",
        event_name: "doctor.finding",
        status: "condition_not_matched",
        attempts: 0,
        last_error: "",
        created_at: "2026-08-24T00:00:00Z",
        test: true,
      },
    ]);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "History" }));
    expect(await screen.findByText("Condition not met")).toBeInTheDocument();
  });

  it("shows the hub's reason when an automation is refused", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listVaults").mockResolvedValue([]);
    vi.spyOn(api, "createAutomation").mockRejectedValue(
      new ApiError("/api/automations", 400, {
        detail: "an automation cannot trigger on 'automation.fired' — loop guard.",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New automation" }));
    const dialog = screen.getByRole("dialog", { name: "New automation" });
    fireEvent.change(within(dialog).getByLabelText(/^name$/i), { target: { value: "x" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /create automation/i }));

    expect(await within(dialog).findByText(/loop guard/i)).toBeInTheDocument();
  });

  it("says plainly when either feature is turned off on this server", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockRejectedValue(NOT_MOUNTED);

    const { unmount } = mount();
    expect(await screen.findByText("Automations are turned off on this palaia")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New automation" })).not.toBeInTheDocument();
    unmount();

    mount(WEBHOOKS);
    expect(
      await screen.findByText("Sending events to a server is turned off on this palaia"),
    ).toBeInTheDocument();
  });

  it("adds an address on the Webhooks tab and shows its signing key once", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockResolvedValue([]);
    const created: CreatedHook = { info: A_HOOK, secret: "shh" };
    const create = vi.spyOn(api, "createHook").mockResolvedValue(created);

    mount(WEBHOOKS);
    expect(await screen.findByText("No addresses yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add address" }));
    const dialog = screen.getByRole("dialog", { name: "Send events to your server" });
    expect(dialog).toHaveTextContent("Leave empty for all events.");
    fireEvent.change(within(dialog).getByLabelText(/address/i), {
      target: { value: "https://example.com/hook" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add address" }));

    // Empty events = every event: the list is left out, the hub's default.
    await waitFor(() => expect(create).toHaveBeenCalledWith({ url: "https://example.com/hook" }));
    expect(await screen.findByText(/copy its signing key now/i)).toBeInTheDocument();
    expect(screen.getByText("shh")).toBeInTheDocument();
  });

  it("keeps the chosen tab in the address", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockResolvedValue([A_HOOK]);

    mount();
    fireEvent.click(await screen.findByRole("tab", { name: "Webhooks" }));

    expect(await screen.findByText("https://example.com/hook")).toBeInTheDocument();
    expect(screen.getByText("All events")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Webhooks" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("Automations — failures are shown, never swallowed (issues 376, 377, 378)", () => {
  it("renders the hub's own words when an address is refused, not [object Object]", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockResolvedValue([]);
    vi.spyOn(api, "createHook").mockRejectedValue(
      new ApiError("/api/hooks", 400, { detail: "The address must start with https://." }),
    );

    mount(WEBHOOKS);
    fireEvent.click(await screen.findByRole("button", { name: "Add address" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/address/i), {
      target: { value: "http://example.com/hook" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add address" }));

    expect(await screen.findByText(/the address must start with https/i)).toBeInTheDocument();
    expect(screen.queryByText(/\[object Object\]/)).not.toBeInTheDocument();
  });

  it("tells the person when turning an automation off is refused", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([ENABLED]);
    vi.spyOn(api, "setAutomationEnabled").mockRejectedValue(
      new ApiError("/api/automations/a1", 403, {
        detail: "Your sign-in changed in another tab — reload this page.",
      }),
    );

    mount();
    fireEvent.click(await screen.findByRole("switch", { name: "notify me" }));

    expect(await screen.findByText(/your sign-in changed/i)).toBeInTheDocument();
  });

  it("says when the automations cannot be loaded — never as an empty list — and retries", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    const list = vi
      .spyOn(api, "listAutomations")
      .mockRejectedValue(new ApiError("/api/automations", 500, { detail: "store is locked" }));

    mount();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load your automations");
    expect(screen.getByText("store is locked")).toBeInTheDocument();
    expect(screen.queryByText("No automations yet")).not.toBeInTheDocument();
    list.mockResolvedValue([ENABLED]);
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("notify me")).toBeInTheDocument();
  });

  it("deletes an automation only after confirming", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([ENABLED]);
    const remove = vi.spyOn(api, "deleteAutomation").mockResolvedValue(undefined);

    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(remove).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog", { name: "Delete notify me?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete automation" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith("a1"));
  });
});

const A_TARGET: TargetInfo = {
  target: {
    kind: "claude_routine",
    name: "triage",
    label: "Triage routine",
    enabled: true,
    max_calls_per_hour: 20,
    routine_id: "trig_abc",
    token_secret: "target-triage-token",
  },
  capabilities: { kind: "claude_routine", can_reply: false, retry: "uncertain", new_run_per_call: true },
  missing_secrets: [],
};

describe("Automations — handing an event to an agent (issue 1103)", () => {
  function openEditor(kind: string) {
    fireEvent.click(screen.getByRole("button", { name: "New automation" }));
    const dialog = screen.getByRole("dialog", { name: "New automation" });
    fireEvent.change(within(dialog).getByLabelText(/^name$/i), { target: { value: "forward" } });
    fireEvent.change(within(dialog).getByLabelText("Then"), { target: { value: kind } });
    return dialog;
  }

  async function mountEmpty() {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listVaults").mockResolvedValue([]);
    const create = vi.spyOn(api, "createAutomation").mockResolvedValue(ENABLED);
    mount();
    await screen.findByText("No automations yet");
    return create;
  }

  it("builds an agent target action with the default text and call limit", async () => {
    vi.spyOn(api, "listTargets").mockResolvedValue([A_TARGET]);
    const create = await mountEmpty();
    const dialog = openEditor("target");

    fireEvent.change(await within(dialog).findByLabelText("Agent target"), {
      target: { value: "triage" },
    });
    expect(within(dialog).getByLabelText("Text to hand over")).toHaveValue(
      "palaia event {{event}}\n{{data}}",
    );
    expect(dialog).toHaveTextContent("everything about it, as text");
    fireEvent.change(within(dialog).getByLabelText("Most calls per hour"), { target: { value: "3" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /create automation/i }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({
        name: "forward",
        trigger_event: "memory.entry.created",
        condition: [],
        action: {
          kind: "target",
          target: "triage",
          text_template: "palaia event {{event}}\n{{data}}",
          max_calls_per_hour: 3,
        },
      }),
    );
  });

  it("says where to add a target when there is none", async () => {
    vi.spyOn(api, "listTargets").mockResolvedValue([]);
    await mountEmpty();
    const dialog = openEditor("target");

    expect(await within(dialog).findByText(/no agent targets yet/i)).toBeInTheDocument();
  });

  it("builds a palaia agent action", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([
      { agent: { name: "scout" } } as unknown as AgentView,
    ]);
    const create = await mountEmpty();
    const dialog = openEditor("agent");

    fireEvent.change(await within(dialog).findByLabelText("palaia agent"), { target: { value: "scout" } });
    fireEvent.change(within(dialog).getByLabelText("Text to hand over"), {
      target: { value: "look at {{data}}" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /create automation/i }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          action: { kind: "agent", agent: "scout", text_template: "look at {{data}}" },
        }),
      ),
    );
  });

  it("builds a messenger action", async () => {
    const create = await mountEmpty();
    const dialog = openEditor("messenger");

    fireEvent.change(within(dialog).getByLabelText("Send to"), { target: { value: "app:claude-code" } });
    fireEvent.change(within(dialog).getByLabelText("Kind of message"), { target: { value: "handoff" } });
    fireEvent.change(within(dialog).getByLabelText("Priority"), { target: { value: "high" } });
    fireEvent.change(within(dialog).getByLabelText("Subject"), { target: { value: "check {{event}}" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /create automation/i }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          action: {
            kind: "messenger",
            to: "app:claude-code",
            message_type: "handoff",
            urgency: "high",
            subject_template: "check {{event}}",
            body_template: "{{data}}",
          },
        }),
      ),
    );
  });

  it("names the inbox connection so it is understood, and explains {{data}}", async () => {
    await mountEmpty();
    const dialog = openEditor("memory_write");

    expect(
      within(dialog).getByRole("option", { name: "Save a note in a memory's inbox" }),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByText("Details you can insert"));
    expect(dialog).toHaveTextContent("{{data}}");
  });

  it("marks a failing automation and says why, on the row and in the history (issue 1389)", async () => {
    const reason = "The external agent refused the credential (401).";
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([{ ...ENABLED, failure: reason }]);
    vi.spyOn(api, "automationDeliveries").mockResolvedValue([
      {
        id: 1,
        automation_id: "a1",
        event_id: "e1",
        event_name: "doctor.finding",
        status: "dead",
        attempts: 5,
        last_error: reason,
        created_at: "2026-08-24T00:00:00Z",
        test: false,
      },
    ]);
    mount();
    expect(await screen.findByText("Failing")).toBeInTheDocument();
    expect(screen.getAllByText(reason)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    await waitFor(() => expect(screen.getAllByText(reason)).toHaveLength(2));
  });

  it("says a delivery was not run because the automation was off (issue 1436)", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([ENABLED]);
    vi.spyOn(api, "automationDeliveries").mockResolvedValue([
      {
        id: 1,
        automation_id: "a1",
        event_id: "e1",
        event_name: "doctor.finding",
        status: "not_run",
        attempts: 0,
        last_error: "",
        created_at: "2026-08-24T00:00:00Z",
        test: false,
      },
    ]);
    mount("/automations", "de");
    fireEvent.click(await screen.findByRole("button", { name: "Verlauf" }));
    expect((await screen.findByText("Nicht ausgeführt")).closest(".pill--neutral")).not.toBeNull();
  });

  it("lists the events an address never got (issue 1389)", async () => {
    vi.spyOn(api, "listHooks").mockResolvedValue([{ ...A_HOOK, failure: "answered with error 500" }]);
    vi.spyOn(api, "hookDeadLetters").mockResolvedValue([
      {
        id: 1,
        hook_id: "h1",
        event_id: "e1",
        event_name: "inbox.captured",
        attempts: 5,
        last_error: "could not be reached",
        created_at: "2026-08-24T00:00:00Z",
      },
    ]);
    mount(WEBHOOKS);
    expect(await screen.findByText("Failing")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dropped events" }));
    expect(await screen.findByText("inbox.captured")).toBeInTheDocument();
    expect(screen.getByText("could not be reached")).toBeInTheDocument();
  });

  it("says when an automation runs as a sentence of its language (issue 1371)", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([
      { ...ENABLED, trigger_event: "memory.entry.created" },
    ]);
    mount("/automations", "de");
    expect(
      await screen.findByText("Wenn eine Notiz erstellt wird: mir eine Benachrichtigung schicken"),
    ).toBeInTheDocument();
  });

  it("describes each kind of automation in one plain line", async () => {
    vi.spyOn(api, "listHooks").mockRejectedValue(NOT_MOUNTED);
    vi.spyOn(api, "listAutomations").mockResolvedValue([
      { ...ENABLED, id: "t", name: "to target", action: { kind: "target", target: "triage", text_template: "x", max_calls_per_hour: 20 } },
      { ...ENABLED, id: "g", name: "to agent", action: { kind: "agent", agent: "scout", text_template: "x" } },
      {
        ...ENABLED,
        id: "m",
        name: "to messenger",
        action: {
          kind: "messenger",
          to: "app:claude-code",
          message_type: "inform",
          urgency: "normal",
          subject_template: "s",
          body_template: "b",
        },
      },
    ]);

    mount();

    expect(await screen.findByText(/hand it to the agent target triage/)).toBeInTheDocument();
    expect(screen.getByText(/start the agent scout/)).toBeInTheDocument();
    expect(screen.getByText(/send a message to Claude Code/)).toBeInTheDocument();
  });
});

/**
 * SPEC-307 acceptance criterion #6: "jargon lint on all screen copy".
 * principles §0.1 — no protocol name, standard, acronym, transport or
 * implementation word in a label, heading, button, pill or option name; the
 * technical term may still live in hint text or a `title` attribute.
 */
describe("Automations copy — no jargon in the surface (system.md §3)", () => {
  const BANNED = [
    /\bwebhook\b/i,
    /\bhmac\b/i,
    /\bjson\b/i,
    /\bsqlite\b/i,
    /\basgi\b/i,
    /\brest\b/i,
    /\burl\b/i,
    /\bapi\b/i,
    /\bhttp\b/i,
    /\bnamespace\b/i,
    /\bvault\b/i,
    /\bclient\b/i,
    /\bcurator\b/i,
  ];

  function scan() {
    const controls = [
      ...screen.queryAllByRole("heading"),
      ...screen.queryAllByRole("button"),
      ...screen.queryAllByRole("option"),
      ...Array.from(document.querySelectorAll(".pill, .card__title, .card__subject, .field__label")),
    ];
    expect(controls.length).toBeGreaterThan(5);
    for (const element of controls) {
      const text = element.textContent ?? "";
      for (const pattern of BANNED) {
        expect(text).not.toMatch(pattern);
      }
    }
  }

  it("on the list, in the New automation dialog, and in every action's fields", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockResolvedValue([]);
    vi.spyOn(api, "listVaults").mockResolvedValue([]);

    mount();
    await screen.findByText("No automations yet");
    scan();

    fireEvent.click(screen.getByRole("button", { name: "New automation" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /add a condition/i }));
    scan();
    const then = within(dialog).getByLabelText("Then");
    vi.spyOn(api, "listTargets").mockResolvedValue([A_TARGET]);
    vi.spyOn(api, "listAgents").mockResolvedValue([]);
    for (const kind of ["memory_write", "stash_set", "notification", "target", "agent", "messenger"]) {
      fireEvent.change(then, { target: { value: kind } });
      scan();
    }
  });

  it("on the Webhooks tab and its dialog", async () => {
    vi.spyOn(api, "listAutomations").mockResolvedValue([]);
    vi.spyOn(api, "listHooks").mockResolvedValue([A_HOOK]);

    mount(WEBHOOKS);
    await screen.findByText("https://example.com/hook");
    fireEvent.click(screen.getByRole("button", { name: "Add address" }));
    scan();
  });
});
