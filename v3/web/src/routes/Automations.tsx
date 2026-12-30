/**
 * Automations (SPEC-307, redesigned for issues 570 and 571): the list first, with
 * "New automation" as the page's one primary action and the ready-made
 * recipes as the empty state; events sent to the person's own server
 * (SPEC-201 #3's webhooks) on a tab of their own. The two are separate
 * configuration surfaces — see `palaia_hub.automations` for why.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";

import {
  AddressInput,
  Button,
  Callout,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  IconButton,
  LabeledInput,
  LoadingState,
  PageHeader,
  StatusPill,
  Switch,
  TabPanel,
  Tabs,
  useToast,
} from "../components";
import type { AutomationInfo, CreatedHook, DeadLetter, HookInfo, TargetInfo } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { nearbyCode } from "../lib/clipboard";
import { docsUrl } from "../lib/docs";
import { describeApiError } from "../lib/errors";
import { exactTime, shortDate, timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { copyAndTell } from "../lib/useCopy";
import { useTabParam } from "../lib/useTabParam";
import { CopyIcon, LinkIcon, TrashIcon } from "../shell/icons";
import { AutomationDialog, AutomationList, type Recipe } from "./AutomationEditor";
import { automationsMessages } from "./Automations.messages";
import { TargetDialog, TargetList } from "./Targets";
import "./automations.css";

/** An example address, not language: the same in every language. */
const EVENTS_ADDRESS_EXAMPLE = "https://example.com/palaia-events";

const VIEWS = ["automations", "targets", "webhooks"] as const;
type View = (typeof VIEWS)[number];

/** A list that is loading, ready, turned off on this server (404) or
 * failed — with the failure's own words. */
type Load<T> = { data: T | null; state: "loading" | "ready" | "off" | "error"; error: string | null };

/** `active` false holds the first load back until the list's tab is opened. */
function useList<T>(load: () => Promise<T>, active = true): [Load<T>, () => void] {
  const [value, setValue] = useState<Load<T>>({ data: null, state: "loading", error: null });
  const refresh = useCallback(() => {
    load()
      .then((data) => setValue({ data, state: "ready", error: null }))
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) {
          setValue({ data: null, state: "off", error: null });
          return;
        }
        // Issue 378: any other failure is said, never shown as empty.
        setValue((prev) => ({ data: prev.data, state: "error", error: describeApiError(err) }));
      });
    // `load` is a stable module-level call in both uses below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (active) refresh();
  }, [active, refresh]);
  return [value, refresh];
}

function HookRow({
  hook,
  onToggle,
  onDelete,
}: {
  hook: HookInfo;
  onToggle: (enabled: boolean) => void;
  onDelete: () => void;
}) {
  const t = useMessages(automationsMessages);
  const locale = useLocale();
  const labelId = useId();
  const allEvents = hook.events.length === 0 || hook.events.includes("*");
  const [showDropped, setShowDropped] = useState(false);
  return (
    <div className="automations-row">
      <div className="automations-row__head">
        <div className="automations-row__main">
          <span className="listrow__title t-mono automations-hook__url" id={labelId}>
            {hook.url}
          </span>
          <span className="listrow__desc">
            {allEvents ? t.allEvents : hook.events.join(", ")}
          </span>
          <span className="listrow__meta" title={exactTime(hook.created_at, locale)}>
            {t.addedOn(shortDate(hook.created_at, locale))}
          </span>
        </div>
        <div className="automations-row__actions">
          {hook.failure ? <StatusPill tone="error">{t.failing}</StatusPill> : null}
          <span className="t-sm t-muted" aria-hidden="true">
            {hook.enabled ? t.on : t.off}
          </span>
          <Switch checked={hook.enabled} onChange={onToggle} labelledBy={labelId} />
          <IconButton title={t.delete} className="iconbtn--danger" onClick={onDelete}>
            <TrashIcon className="icon" />
          </IconButton>
        </div>
      </div>
      {hook.failure ? <p className="t-sm automations-reason">{hook.failure}</p> : null}
      <div className="automations-row__tools">
        <Button
          size="sm"
          variant="plain"
          onClick={() => setShowDropped((shown) => !shown)}
          aria-expanded={showDropped}
        >
          {showDropped ? t.hideDropped : t.showDropped}
        </Button>
      </div>
      {showDropped ? <DroppedEvents hookId={hook.id} /> : null}
    </div>
  );
}

/** The events palaia gave up on, newest first (issue 1389). */
function DroppedEvents({ hookId }: { hookId: string }) {
  const t = useMessages(automationsMessages);
  const locale = useLocale();
  const [dropped, setDropped] = useState<DeadLetter[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api
      .hookDeadLetters(hookId)
      .then((list) => {
        setDropped(list);
        setError(null);
      })
      .catch((err: unknown) => setError(describeApiError(err)));
  }, [hookId]);
  useEffect(load, [load]);

  if (error) return <ErrorState title={t.droppedErrorTitle} details={error} onRetry={load} />;
  if (dropped === null) return <p className="t-sm t-muted">{t.droppedLoading}</p>;
  if (dropped.length === 0) return <p className="t-sm t-muted">{t.noneDropped}</p>;
  return (
    <ul className="automations-log">
      {dropped.map((event) => (
        <li key={event.id}>
          <span title={exactTime(event.created_at, locale)}>
            {timeAgo(event.created_at, undefined, locale)}
          </span>
          <span className="t-mono">{event.event_name}</span>
          <p className="automations-reason">{event.last_error}</p>
        </li>
      ))}
    </ul>
  );
}

function NewHookDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (created: CreatedHook) => void;
}) {
  const t = useMessages(automationsMessages);
  const locale = useLocale();
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create() {
    setError(null);
    if (!url.trim()) {
      setError(t.addressRequired);
      return;
    }
    setSaving(true);
    try {
      const eventList = events
        .split(",")
        .map((e) => e.trim())
        .filter(Boolean);
      // Empty means every event — the hub's own default when the list is left out.
      const created = await api.createHook({
        url: url.trim(),
        ...(eventList.length > 0 ? { events: eventList } : {}),
      });
      setUrl("");
      setEvents("");
      onCreated(created);
    } catch (err) {
      // Issue 377: the hub's own words, never "[object Object]".
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="form"
      title={t.hookDialogTitle}
      description={t.hookDialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {t.cancel}
          </Button>
          <Button variant="primary" onClick={() => void create()} loading={saving}>
            {saving ? t.adding : t.addAddress}
          </Button>
        </>
      }
    >
      <AddressInput
        label={t.addressLabel}
        placeholder={EVENTS_ADDRESS_EXAMPLE}
        title={t.addressTitle}
        value={url}
        onValue={setUrl}
      />
      <LabeledInput
        label={t.eventsLabel}
        optional
        placeholder="memory.entry.created, doctor.finding"
        hint={
          <>
            {t.eventsHint}{" "}
            <a href={docsUrl("/automations/", locale)} target="_blank" rel="noreferrer">
              {t.whichEventsExist}
            </a>
          </>
        }
        value={events}
        onChange={(event) => setEvents(event.target.value)}
      />
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

function WebhooksView({
  hooks,
  onRefresh,
  justCreated,
  onDismissCreated,
}: {
  hooks: Load<HookInfo[]>;
  onRefresh: () => void;
  justCreated: CreatedHook | null;
  onDismissCreated: () => void;
}) {
  const toast = useToast();
  const t = useMessages(automationsMessages);
  const locale = useLocale();
  const [deleting, setDeleting] = useState<HookInfo | null>(null);
  const [busy, setBusy] = useState(false);

  function copy(text: string, button: Element) {
    void copyAndTell(
      toast,
      text,
      {
        copied: t.keyCopied,
        failed: t.keyCopyFailed,
        select: nearbyCode(button),
      },
      locale,
    );
  }

  // Issue 376: a failed toggle/delete says what the hub answered.
  async function toggle(hook: HookInfo, enabled: boolean) {
    try {
      await api.setHookEnabled(hook.id, enabled);
    } catch (err) {
      toast.show(describeApiError(err));
      return;
    }
    onRefresh();
  }

  async function remove(hook: HookInfo) {
    setBusy(true);
    try {
      await api.deleteHook(hook.id);
    } catch (err) {
      toast.show(describeApiError(err));
      setBusy(false);
      return;
    }
    setBusy(false);
    setDeleting(null);
    if (justCreated?.info.id === hook.id) onDismissCreated();
    onRefresh();
  }

  if (hooks.state === "off") {
    return (
      <Callout tone="neutral" title={t.hooksOff} />
    );
  }
  if (hooks.data === null) {
    return hooks.state === "error" ? (
      <ErrorState title={t.hooksErrorTitle} details={hooks.error} onRetry={onRefresh}>
        {t.hooksErrorBody}
      </ErrorState>
    ) : (
      <LoadingState label={t.hooksLoading} />
    );
  }

  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.hooksIntro}</p>
      {justCreated ? (
        <Callout
          tone="ok"
          title={t.createdTitle}
          actions={
            <Button size="sm" variant="plain" onClick={onDismissCreated}>
              {t.done}
            </Button>
          }
        >
          <p>{t.createdBody}</p>
          <div className="snippet snippet--wrap automations-secret">
            <code>{justCreated.secret}</code>
            <IconButton title={t.copy} onClick={(e) => copy(justCreated.secret, e.currentTarget)}>
              <CopyIcon className="icon" />
            </IconButton>
          </div>
        </Callout>
      ) : null}
      {hooks.data.length === 0 ? (
        <EmptyState mark={<LinkIcon className="icon icon--xl" />} title={t.noAddressesTitle}>
          {t.noAddressesBody}
        </EmptyState>
      ) : (
        <div className="card">
          {hooks.data.map((hook) => (
            <HookRow
              key={hook.id}
              hook={hook}
              onToggle={(enabled) => void toggle(hook, enabled)}
              onDelete={() => setDeleting(hook)}
            />
          ))}
        </div>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && void remove(deleting)}
        title={t.stopSendingTitle}
        confirmLabel={t.deleteAddress}
        destructive
        busy={busy}
      >
        <p className="t-mono automations-hook__url">{deleting?.url}</p>
      </ConfirmDialog>
    </div>
  );
}

function AutomationsView({
  automations,
  onRefresh,
  onUseRecipe,
}: {
  automations: Load<AutomationInfo[]>;
  onRefresh: () => void;
  onUseRecipe: (recipe: Recipe) => void;
}) {
  const t = useMessages(automationsMessages);
  if (automations.state === "off") {
    return <Callout tone="neutral" title={t.automationsOff} />;
  }
  if (automations.data === null) {
    return automations.state === "error" ? (
      <ErrorState
        title={t.automationsErrorTitle}
        details={automations.error}
        onRetry={onRefresh}
      >
        {t.automationsErrorBody}
      </ErrorState>
    ) : (
      <LoadingState label={t.automationsLoading} />
    );
  }
  return (
    <AutomationList automations={automations.data} onChanged={onRefresh} onUseRecipe={onUseRecipe} />
  );
}

export function Automations() {
  const toast = useToast();
  const t = useMessages(automationsMessages);
  const [view, setView] = useTabParam(VIEWS);
  const [automations, refreshAutomations] = useList(() => api.listAutomations());
  const [hooks, refreshHooks] = useList(() => api.listHooks());
  const [targets, refreshTargets] = useList(() => api.listTargets(), view === "targets");
  const [targetDialog, setTargetDialog] = useState<{ info: TargetInfo | null; n: number } | null>(
    null,
  );
  const [dialog, setDialog] = useState<{ recipe: Recipe | null; n: number } | null>(null);
  const [hookDialog, setHookDialog] = useState(false);
  const [justCreated, setJustCreated] = useState<CreatedHook | null>(null);
  // Each opening of the dialog starts clean (it is keyed by this counter).
  const openings = useRef(0);

  function openNew(recipe: Recipe | null) {
    openings.current += 1;
    setDialog({ recipe, n: openings.current });
  }

  function openTarget(info: TargetInfo | null) {
    openings.current += 1;
    setTargetDialog({ info, n: openings.current });
  }

  const primary =
    view === "automations" ? (
      automations.state !== "off" ? (
        <Button variant="primary" onClick={() => openNew(null)}>
          {t.newAutomation}
        </Button>
      ) : null
    ) : view === "targets" ? (
      targets.state !== "off" ? (
        <Button variant="primary" onClick={() => openTarget(null)}>
          {t.addTarget}
        </Button>
      ) : null
    ) : hooks.state !== "off" ? (
      <Button variant="primary" onClick={() => setHookDialog(true)}>
        {t.addAddress}
      </Button>
    ) : null;

  return (
    <div className="stack">
      <PageHeader
        title={t.title}
        description={t.description}
        actions={primary}
      />
      <Tabs<View>
        label={t.title}
        idPrefix="automations"
        value={view}
        onChange={setView}
        items={[
          { id: "automations", label: t.tabAutomations },
          { id: "targets", label: t.tabTargets },
          { id: "webhooks", label: t.tabWebhooks },
        ]}
      />
      <TabPanel idPrefix="automations" id={view}>
        {view === "automations" ? (
          <AutomationsView
            automations={automations}
            onRefresh={refreshAutomations}
            onUseRecipe={(recipe) => openNew(recipe)}
          />
        ) : view === "targets" ? (
          <TargetList targets={targets} onRefresh={refreshTargets} onEdit={openTarget} />
        ) : (
          <WebhooksView
            hooks={hooks}
            onRefresh={refreshHooks}
            justCreated={justCreated}
            onDismissCreated={() => setJustCreated(null)}
          />
        )}
      </TabPanel>

      {dialog ? (
        <AutomationDialog
          key={dialog.n}
          open
          prefill={dialog.recipe}
          onClose={() => setDialog(null)}
          onCreated={(created) => {
            setDialog(null);
            toast.show(t.isOn(created.name));
            refreshAutomations();
          }}
        />
      ) : null}
      {targetDialog ? (
        <TargetDialog
          key={targetDialog.n}
          info={targetDialog.info}
          onClose={() => setTargetDialog(null)}
          onSaved={() => {
            setTargetDialog(null);
            refreshTargets();
          }}
        />
      ) : null}
      <NewHookDialog
        open={hookDialog}
        onClose={() => setHookDialog(false)}
        onCreated={(created) => {
          setHookDialog(false);
          setJustCreated(created);
          refreshHooks();
        }}
      />
    </div>
  );
}
