/**
 * The wizard's steps and their state, derived from the hub's own setup
 * status (issues 559, 561): a step is done when the hub has it, skipped
 * when the owner said so, never because the wizard moved past it.
 */
import type { SetupStatus } from "../../lib/api/client";

export type StepId =
  | "goal"
  | "memory"
  | "account"
  | "cloud"
  | "connect"
  | "model"
  | "consolidation";
export type StepState = "done" | "skipped" | "attention" | "todo";

/** A step and its state; its name comes from the page's language
 * (`Onboarding.messages.tsx`). */
export interface StepView {
  id: StepId;
  state: StepState;
}

export type Goal = "cloud" | "private";

/** The goal shown before the owner chose one: cloud, the usual setup. */
export function goalOf(status: SetupStatus): Goal {
  return status.goal ?? "cloud";
}

/** The account exists and the dashboard is set to ask for it, but the running
 * palaia does not yet: the account step's restart is still to do, so the step
 * stays open until the hub confirms it. For every goal, because the dashboard
 * is open to anyone until then, whatever becomes of the cloud step (issue
 * 1364). */
export function signInPending(status: SetupStatus): boolean {
  return (
    status.owner_configured && status.configured_dashboard_sign_in && !status.dashboard_sign_in
  );
}

/** Whether `id` names a step of this setup (the `?step=` link). */
export function isStepOf(views: StepView[], id: string | null): id is StepId {
  return views.some((view) => view.id === id);
}

/** What the hub says about the model choice (SPEC-701): `chosen` once an
 * AI tool or an API key is set. */
export interface ModelAnswer {
  chosen: boolean;
}

/** `model` is `null` on a hub without model access (no `/api/model`): that
 * setup has no model step. */
export function stepViews(status: SetupStatus, model: ModelAnswer | null = null): StepView[] {
  const goal = goalOf(status);
  const skipped = new Set(status.skipped);
  const views: StepView[] = [
    {
      id: "goal",
      state: status.goal ? "done" : "todo",
    },
    {
      id: "memory",
      state: status.vaults.length ? "done" : "todo",
    },
    {
      id: "account",
      state: status.owner_configured
        ? signInPending(status)
          ? "attention"
          : "done"
        : goal === "private" && skipped.has("account")
          ? "skipped"
          : "todo",
    },
  ];
  if (goal === "cloud") {
    const turnedOn =
      status.configured_mode === "cloud" && status.configured_sign_in;
    views.push({
      id: "cloud",
      // Done only once the hub reached its own public address and every
      // check passed — configuration alone does not prove the tunnel.
      state: status.cloud_ready && status.cloud_verified
        ? "done"
        : skipped.has("cloud")
          ? "skipped"
          : turnedOn
            ? "attention"
            : "todo",
    });
  }
  views.push({
    id: "connect",
    state: status.client_connected
      ? "done"
      : skipped.has("client")
        ? "skipped"
        : "todo",
  });
  if (model) {
    // "No model" is an answer, too (SPEC-702 "The user decides"): the hub
    // keeps it as the step being left out on purpose.
    views.push({
      id: "model",
      state: model.chosen || skipped.has("model") ? "done" : "todo",
    });
  }
  if (status.consolidation_unanswered !== undefined) {
    // SPEC-702 "The user decides": whether and when each memory is tidied up
    // is asked before anything happens. There is no skipping — "Don't tidy
    // up" is the way to say no — so the step is done only once the hub has
    // no memory left that nobody answered for. Without a memory there was
    // nothing to answer yet (issue 1399).
    views.push({
      id: "consolidation",
      state:
        status.vaults.length > 0 && status.consolidation_unanswered.length === 0 ? "done" : "todo",
    });
  }
  return views;
}

/** Whether the setup must not be finished yet: a memory's consolidation is
 * unanswered (the hub refuses `completed: true` then, too). */
export function consolidationOpen(status: SetupStatus): boolean {
  return (status.consolidation_unanswered?.length ?? 0) > 0;
}

/** The first step still to do — or `null` when every step is done or skipped. */
export function firstOpenStep(views: StepView[]): StepId | null {
  return (
    views.find((view) => view.state === "todo" || view.state === "attention")
      ?.id ?? null
  );
}
