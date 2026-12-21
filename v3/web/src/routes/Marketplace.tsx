/**
 * Add-ons (SPEC-304, redesigned for issues 570 and 571): tools installed once in
 * palaia that every connected AI app can use. Its texts are in
 * `Marketplace.messages.ts`.
 *
 * Two tabs, kept in the address: **Installed** (the default — what runs,
 * what has an update) and **Browse** (SPEC-303's merged list: palaia's
 * official add-ons or the reviewed index this hub follows, and entries added
 * by hand, in one shape; the official MCP registry is no source since rc16,
 * owner decision 2026-12-12). `?install=<id>` — the add-on MCP App's
 * "Install and connect" link — opens Browse with that entry's install panel,
 * or, for an add-on installed already, that add-on under Installed
 * (`?addon=<key>`, which Browse's "Manage" opens too; issue 1224).
 *
 * Every install goes through the same two steps regardless of kind: the
 * install panel (kind, source, review state and what it needs — always shown
 * before `POST …/install` can succeed: the hub refuses one without a fresh
 * consent token) and, for `remote`/`container` entries, a form generated
 * from the entry's `config_schema`. A `skill`/`mcpb`/`plugin` entry is set
 * up in the AI app itself, so this page only lists it and hands off.
 *
 * An installed add-on's settings change in place (issue 844): its
 * "Settings" action opens the same form, filled with its plain values; a
 * secret shows only that a value is saved, and is replaced or removed.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardHeader,
  ConfigSchemaForm,
  ConfirmDialog,
  Disclosure,
  EmptyState,
  ErrorState,
  LinkButton,
  ListRow,
  LoadingState,
  PageHeader,
  StatusPill,
  TabPanel,
  Tabs,
  useToast,
  type ConfigFormValues,
} from "../components";
import { configDefaults, missingRequiredFields } from "../lib/configSchema";
import type {
  AddonRoute,
  GatewayProfile,
  GatewayUpstream,
  InstalledAddon,
  MarketConfigSchema,
  MarketEntry,
  MarketEntryKind,
  PlanPreview,
  OfficialCatalogStatus,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { docsUrl } from "../lib/docs";
import { describeApiError } from "../lib/errors";
import { shortDate } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { SEARCH_DEBOUNCE_MS, useDebouncedValue } from "../lib/useDebouncedValue";
import { MarketplaceIcon, SearchIcon } from "../shell/icons";
import { SignInControls, SignInDialog } from "./AddonSignIn";
import { needsSignIn, type SignInTarget } from "./addonSignInState";
import { marketplaceMessages } from "./Marketplace.messages";
import "./addons.css";

type Messages = (typeof marketplaceMessages)["byLocale"]["en"];

const HANDED_OFF_KINDS: MarketEntryKind[] = ["skill", "mcpb", "plugin"];

const KIND_KEY = {
  remote: "kindRemote",
  container: "kindContainer",
  mcpb: "kindMcpb",
  skill: "kindSkill",
  plugin: "kindPlugin",
} as const satisfies Record<MarketEntryKind, string>;

type View = "installed" | "browse";

/** A publisher worth naming: not an "unknown" placeholder, and a
 * repository address shortened to its host and path. */
function publisherOf(entry: MarketEntry): string | null {
  const raw = (entry.maintainer ?? "").trim();
  if (!raw || raw.toLowerCase() === "unknown") return null;
  return raw.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

/** The hub's own notes may quote config keys in backticks; show plain text. */
function plain(text: string): string {
  return text.replace(/`/g, "");
}

function ReviewPill({ entry }: { entry: MarketEntry }) {
  const t = useMessages(marketplaceMessages);
  return entry.verified ? (
    <StatusPill tone="ok">{t.reviewed}</StatusPill>
  ) : (
    <StatusPill tone="neutral">{t.unreviewed}</StatusPill>
  );
}

/** The form values to keep when another plan replaces the one shown: no
 * secret typed for the old one is carried over (rc16 review: a key typed for
 * one address must not go to another), and the new form's defaults fill in. */
function valuesForPlan(
  values: ConfigFormValues,
  previous: PlanPreview | null,
  next: PlanPreview,
): ConfigFormValues {
  const secret = new Set(
    [previous?.config_schema, next.config_schema].flatMap((schema) =>
      Object.entries(schema?.properties ?? {})
        .filter(([, prop]) => prop.type === "secret")
        .map(([key]) => key),
    ),
  );
  const kept = Object.fromEntries(
    Object.entries(values).filter(([key]) => previous === null || !secret.has(key)),
  );
  return { ...configDefaults(next.config_schema), ...kept };
}

function InstallPanel({
  entry,
  profiles,
  onInstalled,
}: {
  entry: MarketEntry;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
}) {
  const t = useMessages(marketplaceMessages);
  const toast = useToast();
  const [config, setConfig] = useState<ConfigFormValues>({});
  const [selectedProfiles, setSelectedProfiles] = useState<Set<string>>(
    new Set(profiles.some((p) => p.path === "default") ? ["default"] : []),
  );
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Issue 349, ADR-008 and the rc16 review: everything this panel shows
  // about what would be installed — the address or the exact version (digest),
  // the access it gets and the settings form — comes from the hub's plan,
  // and the consent is bound to that plan. The list entry may be older.
  const [plan, setPlan] = useState<PlanPreview | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const schema = plan?.config_schema ?? null;
  const missing = missingRequiredFields(schema, config);

  const showPlan = useCallback((previous: PlanPreview | null, next: PlanPreview) => {
    setConfig((values) => valuesForPlan(values, previous, next));
    setPlan(next);
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .getMarketPlan(entry.id)
      .then((preview) => {
        if (!cancelled) showPlan(null, preview);
      })
      .catch((err: unknown) => {
        if (!cancelled) setPlanError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [entry.id, showPlan]);

  function toggleProfile(path: string, on: boolean) {
    setSelectedProfiles((prev) => {
      const next = new Set(prev);
      if (on) next.add(path);
      else next.delete(path);
      return next;
    });
  }

  async function refreshPlan(previous: PlanPreview | null) {
    setPlan(null);
    setPlanError(null);
    try {
      showPlan(previous, await api.getMarketPlan(entry.id));
    } catch (err) {
      setPlanError(describeApiError(err));
    }
  }

  async function install() {
    if (!plan) return;
    setInstalling(true);
    setError(null);
    try {
      const consent = await api.issueMarketConsent(entry.id);
      // rc16 review: the consent is bound to what the hub would install now.
      // If that is not what this panel showed — another address, another
      // version, other access or settings — show the new plan and let the
      // person decide again instead of installing it unseen.
      if (consent.preview.plan_hash !== plan.plan_hash) {
        showPlan(plan, consent.preview);
        setError(t.planChanged);
        return;
      }
      const addon = await api.installMarketEntry(entry.id, {
        consent_token: consent.token,
        config,
        profiles: [...selectedProfiles],
      });
      toast.show(
        needsSignIn(addon.sign_in) ? t.installedSignInToast(entry.name) : t.installedToast(entry.name),
      );
      onInstalled(addon);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // It changed between the consent and the install: same as above.
        setError(t.planChanged);
        await refreshPlan(plan);
      } else {
        setError(describeApiError(err));
      }
    } finally {
      setInstalling(false);
    }
  }

  return (
    <div className="stack stack--4 addons-install">
      {!entry.verified ? (
        <Callout tone="warn" title={t.notReviewedTitle}>
          {entry.provenance === "manual" ? t.addedByYou : t.notReviewedListed}
        </Callout>
      ) : null}

      <div className="stack stack--2">
        <span className="field__label">{t.needsLabel}</span>
        <ul className="addons-needs">
          {plan ? (
            <>
              <li data-testid="install-permissions">
                {plan.permissions.length === 0
                  ? t.needsNothing
                  : t.needsAccess(permissionWords(plan.permissions, t))}
              </li>
              {plan.kind === "container" ? (
                <li data-testid="install-plan">
                  {t.runsVersion} <code>{plan.image}</code>
                </li>
              ) : (
                <li data-testid="install-target">
                  {t.connectsTo} <code>{plan.url}</code>
                </li>
              )}
              {plan.sign_in ? <li data-testid="install-sign-in">{t.needsSignIn}</li> : null}
            </>
          ) : !planError ? (
            <li>{entry.kind === "container" ? t.lookingUpVersion : t.lookingUpAddress}</li>
          ) : null}
        </ul>
        {planError ? (
          <p className="field__error" role="alert">
            {t.cannotInstall(planError)}
          </p>
        ) : null}
      </div>

      {plan ? <ConfigSchemaForm schema={schema} values={config} onChange={setConfig} /> : null}

      {profiles.length > 1 ? (
        <Disclosure summary={t.toolSets}>
          <div className="stack stack--2">
            {profiles.map((profile) => (
              <label key={profile.path} className="checkrow">
                <input
                  type="checkbox"
                  checked={selectedProfiles.has(profile.path)}
                  onChange={(event) => toggleProfile(profile.path, event.target.checked)}
                />
                <span>{profile.label ?? profile.path}</span>
              </label>
            ))}
          </div>
        </Disclosure>
      ) : null}

      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}

      <div>
        <Button
          variant="primary"
          onClick={() => void install()}
          loading={installing}
          disabled={missing.length > 0 || !plan}
        >
          {installing ? t.installing : t.install}
        </Button>
      </div>
    </div>
  );
}

function EntryCard({
  entry,
  open,
  onToggle,
  profiles,
  onInstalled,
  installed,
  onManage,
}: {
  entry: MarketEntry;
  open: boolean;
  onToggle: () => void;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
  /** Issue 1219: already installed here — marked, and managed under Installed. */
  installed: boolean;
  onManage: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const handedOff = HANDED_OFF_KINDS.includes(entry.kind);
  const publisher = publisherOf(entry);

  return (
    <Card>
      <CardHeader
        title={entry.name}
        description={entry.one_liner}
        actions={
          installed ? (
            <>
              <StatusPill tone="ok">{t.installedPill}</StatusPill>
              <Button size="sm" onClick={onManage}>
                {t.manage}
              </Button>
            </>
          ) : (
            <>
              <ReviewPill entry={entry} />
              <Button size="sm" onClick={onToggle} aria-expanded={open}>
                {open ? t.close : t.details}
              </Button>
            </>
          )
        }
      />
      <CardBody className="stack stack--3">
        <p className="t-sm t-muted">
          {installed ? t.installedHere : t[KIND_KEY[entry.kind]]}
          {publisher ? t.byPublisher(publisher) : ""}
        </p>
        {open && !installed ? (
          handedOff ? (
            <div className="stack stack--3">
              <p className="t-sm">{t.handedOff}</p>
              <div>
                <LinkButton variant="primary" to="/apps">
                  {t.goToApps}
                </LinkButton>
              </div>
            </div>
          ) : (
            <InstallPanel entry={entry} profiles={profiles} onInstalled={onInstalled} />
          )
        ) : null}
      </CardBody>
    </Card>
  );
}

/** The body of the update dialog (issue 1217): what changes for the owner in
 * plain words, and only what needs their action by name. The exact pinned
 * image the owner agrees to (ADR-008) stays one click away. */
function UpdateSummary({
  addon,
  update,
  t,
}: {
  addon: InstalledAddon;
  update: {
    image: string;
    permissions: string[];
    settings: SettingsChange;
    schema: MarketConfigSchema | null;
    reviewed: boolean;
  };
  t: Messages;
}) {
  const version = imageVersion(update.image);
  // Issue 1223: the owner agrees to the image (ADR-008). Where it comes from
  // is said outright when that changed, and the exact image is shown open
  // when the version alone does not show the change or palaia has not
  // reviewed the entry.
  const before = imageRepository(addon.installed_ref);
  const now = imageRepository(update.image);
  const moved = before !== null && now !== null && before !== now;
  const showImage =
    moved || !update.reviewed || version === null || version === imageVersion(addon.installed_ref);
  const { kept, dropped, added, changed } = update.settings;
  const mustSet = requiredNew(added, update.schema);
  return (
    <>
      <p>{version ? t.updateIntro(addon.name, version) : t.updateIntroNoVersion(addon.name)}</p>
      <div data-testid="update-settings" className="stack stack--2">
        {kept.length > 0 && dropped.length === 0 && changed.length === 0 ? (
          <p>{t.updateKeepsAll}</p>
        ) : null}
        {mustSet.length > 0 ? (
          <p>{t.updateNeedsSettings(settingTitles(mustSet, update.schema))}</p>
        ) : added.length > 0 ? (
          <p>{t.updateNewSettings}</p>
        ) : null}
        {dropped.length > 0 ? (
          <p>{t.updateDrops(settingTitles(dropped, addon.config_schema))}</p>
        ) : null}
        {changed.length > 0 ? (
          <p role="alert">{t.updateChanged(settingTitles(changed, update.schema, addon.config_schema))}</p>
        ) : null}
      </div>
      {moved ? (
        <p role="alert" data-testid="update-source">
          {t.updateNewSource(now, before)}
        </p>
      ) : null}
      <p data-testid="update-permissions">
        {update.permissions.length === 0
          ? t.needsNothing
          : t.needsAccess(permissionWords(update.permissions, t))}
      </p>
      <Disclosure summary={t.technicalDetails} defaultOpen={showImage}>
        <p>
          {t.exactVersion} <code>{update.image}</code>
        </p>
      </Disclosure>
    </>
  );
}

interface SettingsChange {
  kept: string[];
  dropped: string[];
  added: string[];
  changed: string[];
}

/** Permissions in words for the owner (issue 1217). */
function permissionWords(permissions: string[], t: Messages): string {
  return permissions.map((permission) => t.permissionName(permission)).join(", ");
}

/** The version tag of a pinned image (`…/browser:0.2.0@sha256:…` → `0.2.0`),
 * or `null` when it has none worth showing. */
function imageVersion(image: string): string | null {
  const name = image.split("@")[0] ?? "";
  const colon = name.lastIndexOf(":");
  if (colon <= name.lastIndexOf("/")) return null;
  const tag = name.slice(colon + 1);
  return tag && tag !== "latest" ? tag : null;
}

/** The repository of an image reference, without tag and digest
 * (`ghcr.io/acme/tool:1.0@sha256:…` → `ghcr.io/acme/tool`); `null` when empty. */
function imageRepository(image: string): string | null {
  const name = image.split("@")[0] ?? "";
  const colon = name.lastIndexOf(":");
  const repository = colon > name.lastIndexOf("/") ? name.slice(0, colon) : name;
  return repository || null;
}

/** Settings by the title their form shows, not by their environment name
 * (issue 1217); the first schema that declares one names it. */
function settingTitles(names: string[], ...schemas: (MarketConfigSchema | null | undefined)[]): string {
  return names
    .map((name) => {
      for (const schema of schemas) {
        for (const [key, prop] of Object.entries(schema?.properties ?? {})) {
          if (key.toUpperCase() === name) return prop.title ?? key.replace(/_/g, " ");
        }
      }
      return name.toLowerCase().replace(/_/g, " ");
    })
    .join(", ");
}

/** New settings the owner has to fill in: required, and without a default. */
function requiredNew(added: string[], schema: MarketConfigSchema | null): string[] {
  const required = new Set((schema?.required ?? []).map((key) => key.toUpperCase()));
  return added.filter((name) => {
    if (!required.has(name)) return false;
    const entry = Object.entries(schema?.properties ?? {}).find(([key]) => key.toUpperCase() === name);
    return entry?.[1].default === undefined;
  });
}

/** What an update does with the settings an add-on was installed with
 * (rc16 review H4.2) — the rule the hub applies: a setting the new version
 * declares and keeps the same way carries over; one it no longer declares
 * is deleted; one it keeps differently needs a reinstall. */
function compareSettings(
  installed: Record<string, "plain" | "secret">,
  schema: MarketConfigSchema | null,
): SettingsChange {
  const declared = new Map<string, "plain" | "secret" | "path">();
  for (const [name, prop] of Object.entries(schema?.properties ?? {})) {
    const kind = prop.type === "secret" ? "secret" : prop.format === "path" ? "path" : "plain";
    declared.set(name.toUpperCase(), kind);
  }
  const change: SettingsChange = { kept: [], dropped: [], added: [], changed: [] };
  for (const [name, kind] of Object.entries(installed)) {
    const now = declared.get(name);
    if (now === undefined) change.dropped.push(name);
    else if (now === kind) change.kept.push(name);
    else change.changed.push(name);
  }
  for (const name of declared.keys()) {
    if (!(name in installed)) change.added.push(name);
  }
  for (const list of Object.values(change)) list.sort();
  return change;
}

/** The form's values for an installed add-on's plain settings, which the hub
 * keeps as text: a switch from "True"/"False", a number from its digits. */
function formValuesOf(addon: InstalledAddon): ConfigFormValues {
  const values: ConfigFormValues = {};
  const properties = addon.config_schema?.properties ?? {};
  for (const [key, raw] of Object.entries(addon.config ?? {})) {
    const prop = properties[key];
    if (prop?.type === "boolean") values[key] = raw.toLowerCase() === "true";
    else if (prop?.type === "number" && raw !== "" && !Number.isNaN(Number(raw)))
      values[key] = Number(raw);
    else values[key] = raw;
  }
  return values;
}

/** The values the owner changed in the settings form (issue 1092): only these
 * are sent, so a second dialog opened on the same values never sends back a
 * value another one changed meanwhile. An empty field and an unset one are
 * the same. */
function editedValues(values: ConfigFormValues, initial: ConfigFormValues): ConfigFormValues {
  const edited: ConfigFormValues = {};
  for (const [key, value] of Object.entries(values)) {
    if ((value ?? "") !== (initial[key] ?? "")) edited[key] = value;
  }
  return edited;
}

/** Issue 844: change an installed add-on's settings without reinstalling it. */
function SettingsDialog({
  addon,
  onCancel,
  onSaved,
}: {
  addon: InstalledAddon;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const toast = useToast();
  const [initial] = useState<ConfigFormValues>(() => formValuesOf(addon));
  const [values, setValues] = useState<ConfigFormValues>(initial);
  const [cleared, setCleared] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const schema = addon.config_schema ?? null;
  const stored = addon.secrets_set ?? [];
  // A saved secret left empty counts as filled in, unless it is being removed.
  const filled: ConfigFormValues = { ...values };
  for (const key of stored) {
    if (!cleared.includes(key) && !filled[key]) filled[key] = "saved";
  }
  const missing = missingRequiredFields(schema, filled);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await api.changeAddonSettings(addon.upstream_key, {
        config: editedValues(values, initial),
        clear: cleared,
      });
      toast.show(t.settingsSavedToast(addon.name));
      onSaved();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <ConfirmDialog
      open
      onCancel={onCancel}
      onConfirm={() => void save()}
      title={t.settingsTitle(addon.name)}
      confirmLabel={t.settingsSave}
      busy={saving}
      confirmDisabled={missing.length > 0}
    >
      <div className="stack stack--3" data-testid="addon-settings">
        <p>{addon.kind === "container" ? t.settingsRestarts : t.settingsReconnects}</p>
        <ConfigSchemaForm
          schema={schema}
          values={values}
          onChange={setValues}
          storedSecrets={stored}
          cleared={cleared}
          onClearedChange={setCleared}
        />
        {error ? (
          <p className="field__error" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    </ConfirmDialog>
  );
}

/** How often a row follows a proxy or Tailscale route's state (issue 1204).
 * The add-on checks it every 30 s, every 5 s while it is down, and Docker
 * runs its health check every 15 s. */
const ROUTE_POLL_MS = 10_000;

/** Issue 1204: the add-on's route, and while it is not the direct one,
 * whether it works, followed while the row is on screen. */
function useAddonRoute(addon: InstalledAddon): AddonRoute | null {
  const listed = addon.route;
  // What the last poll said, and about which listing: a new listing (the
  // owner changed the settings) wins over an older poll.
  const [polled, setPolled] = useState<{
    of: AddonRoute | null | undefined;
    route: AddonRoute | null;
  } | null>(null);
  const route = polled !== null && polled.of === listed ? polled.route : (listed ?? null);
  // Followed while the listed route is not direct, until a poll says it
  // is (#1208): a poll without a route (the add-on just restarted, or its
  // health check failed once) does not end it, so the line comes back.
  const follow =
    listed != null && listed.route !== "direct" && (route === null || route.route !== "direct");
  useEffect(() => {
    if (!follow) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      api
        .installedAddonRoute(addon.upstream_key)
        .then((answer) => {
          if (!cancelled) setPolled({ of: listed, route: answer.route ?? null });
        })
        .catch(() => undefined);
    }, ROUTE_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [follow, addon.upstream_key, listed]);
  return route;
}

function RouteLine({ route }: { route: AddonRoute }) {
  const t = useMessages(marketplaceMessages);
  const where =
    route.route === "direct"
      ? t.routeDirect
      : route.target || (route.route === "proxy" ? t.routeProxy : t.routeTailscale);
  const state =
    route.route === "direct" || !route.state
      ? null
      : route.state === "reachable"
        ? t.routeReachable
        : route.state === "starting"
          ? t.routeStarting
          : route.detail
            ? `${t.routeUnreachable}: ${route.detail}`
            : t.routeUnreachable;
  return (
    <span className="addons-row__route" data-testid="addon-route">
      {`${t.routeLabel}: ${where}`}
      {state ? ` · ${state}` : null}
    </span>
  );
}

function InstalledRow({
  addon,
  onChanged,
  onSignIn,
  focused,
}: {
  addon: InstalledAddon;
  onChanged: () => void;
  onSignIn: (target: SignInTarget) => void;
  focused: boolean;
}) {
  const t = useMessages(marketplaceMessages);
  const titleId = `addon-${addon.upstream_key}`;
  useEffect(() => {
    if (focused) {
      document.getElementById(titleId)?.closest(".listrow")?.scrollIntoView?.({ block: "center" });
    }
  }, [focused, titleId]);
  const toast = useToast();
  const [busy, setBusy] = useState<"update" | "remove" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [editing, setEditing] = useState(false);
  const hasSettings = Object.keys(addon.config_schema?.properties ?? {}).length > 0;
  const route = useAddonRoute(addon);
  // ADR-008: the new version runs only after the owner saw it and agreed.
  const [pendingUpdate, setPendingUpdate] = useState<{
    token: string;
    image: string;
    permissions: string[];
    settings: SettingsChange;
    schema: MarketConfigSchema | null;
    reviewed: boolean;
  } | null>(null);

  async function reviewUpdate() {
    setBusy("update");
    try {
      const [consent, entry] = await Promise.all([
        api.issueMarketConsent(addon.entry_id),
        // Whether palaia reviewed it (issue 1223); unknown counts as not.
        api.getMarketEntry(addon.entry_id).catch(() => null),
      ]);
      setPendingUpdate({
        token: consent.token,
        image: consent.preview.image ?? "",
        permissions: consent.preview.permissions,
        settings: compareSettings(addon.settings, consent.preview.config_schema),
        schema: consent.preview.config_schema,
        reviewed: entry?.verified === true,
      });
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  async function update() {
    if (!pendingUpdate) return;
    setBusy("update");
    try {
      await api.updateInstalledAddon(addon.upstream_key, pendingUpdate.token);
      toast.show(t.updatedToast(addon.name));
      setPendingUpdate(null);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  async function uninstall() {
    setBusy("remove");
    try {
      await api.uninstallAddon(addon.upstream_key);
      toast.show(t.removedToast(addon.name));
      setConfirming(false);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <ListRow
        icon={<MarketplaceIcon className="icon" />}
        title={addon.name}
        labelId={titleId}
        selected={focused}
        description={
          route ? (
            <>
              {addon.status}
              <RouteLine route={route} />
            </>
          ) : (
            addon.status
          )
        }
        trailing={
          <span className="addons-row__actions">
            {needsSignIn(addon.sign_in) ? null : (
              <StatusPill tone={addon.up ? "ok" : "error"}>
                {addon.up ? t.running : t.notRunning}
              </StatusPill>
            )}
            <SignInControls
              target={{
                upstreamKey: addon.upstream_key,
                name: addon.name,
                signIn: addon.sign_in ?? null,
              }}
              onSignIn={onSignIn}
              onChanged={onChanged}
            />
            {addon.screen ? (
              <LinkButton size="sm" to={`/add-ons/${encodeURIComponent(addon.upstream_key)}/screen`}>
                {t.openScreen}
              </LinkButton>
            ) : null}
            {hasSettings ? (
              <Button size="sm" onClick={() => setEditing(true)} disabled={busy !== null}>
                {t.settings}
              </Button>
            ) : null}
            {addon.update_available ? (
              <Button
                size="sm"
                onClick={() => void reviewUpdate()}
                loading={busy === "update" && !pendingUpdate}
                disabled={busy !== null}
              >
                {t.update}
              </Button>
            ) : null}
            <Button
              size="sm"
              variant="destructive"
              onClick={() => setConfirming(true)}
              disabled={busy !== null}
            >
              {t.remove}
            </Button>
          </span>
        }
      />
      <ConfirmDialog
        open={pendingUpdate !== null}
        onCancel={() => setPendingUpdate(null)}
        onConfirm={() => void update()}
        title={t.updateTitle(addon.name)}
        confirmLabel={t.updateConfirm}
        busy={busy === "update"}
        confirmDisabled={(pendingUpdate?.settings.changed.length ?? 0) > 0}
      >
        {pendingUpdate ? <UpdateSummary addon={addon} update={pendingUpdate} t={t} /> : null}
      </ConfirmDialog>
      {editing ? (
        <SettingsDialog
          addon={addon}
          onCancel={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            onChanged();
          }}
        />
      ) : null}
      <ConfirmDialog
        open={confirming}
        onCancel={() => setConfirming(false)}
        onConfirm={() => void uninstall()}
        title={t.removeTitle(addon.name)}
        confirmLabel={t.removeConfirm}
        destructive
        busy={busy === "remove"}
      >
        <p>{t.removeText}</p>
      </ConfirmDialog>
    </>
  );
}

/** A server connected by hand (not from Browse) that uses a sign-in. */
function OtherSignInRow({
  upstream,
  onChanged,
  onSignIn,
}: {
  upstream: GatewayUpstream;
  onChanged: () => void;
  onSignIn: (target: SignInTarget) => void;
}) {
  const t = useMessages(marketplaceMessages);
  return (
    <ListRow
      icon={<MarketplaceIcon className="icon" />}
      title={upstream.display_name}
      description={upstream.sign_in?.detail}
      trailing={
        <span className="addons-row__actions">
          {needsSignIn(upstream.sign_in) ? null : (
            <StatusPill tone={upstream.up ? "ok" : "error"}>
              {upstream.up ? t.running : t.notRunning}
            </StatusPill>
          )}
          <SignInControls
            target={{
              upstreamKey: upstream.key,
              name: upstream.display_name,
              signIn: upstream.sign_in ?? null,
            }}
            onSignIn={onSignIn}
            onChanged={onChanged}
          />
        </span>
      }
    />
  );
}

function InstalledView({
  installed,
  others,
  error,
  onRetry,
  onChanged,
  onBrowse,
  onSignIn,
  focusKey,
}: {
  installed: InstalledAddon[] | null;
  /** Servers connected by hand that use a sign-in (SPEC-706). */
  others: GatewayUpstream[];
  error: string | null;
  onRetry: () => void;
  onChanged: () => void;
  onBrowse: () => void;
  onSignIn: (target: SignInTarget) => void;
  /** The add-on to show: marked and scrolled to (issue 1224). */
  focusKey: string | null;
}) {
  const t = useMessages(marketplaceMessages);
  if (installed === null) {
    if (error) {
      return (
        <ErrorState title={t.installedErrorTitle} details={error} onRetry={onRetry}>
          {t.installedErrorText}
        </ErrorState>
      );
    }
    return <LoadingState label={t.installedLoading} />;
  }
  if (installed.length === 0 && others.length === 0) {
    return (
      <EmptyState
        mark={<MarketplaceIcon className="icon icon--xl" />}
        title={t.noneInstalledTitle}
        actions={
          <Button variant="primary" onClick={onBrowse}>
            {t.browseButton}
          </Button>
        }
      >
        {t.noneInstalledText}
      </EmptyState>
    );
  }
  const updates = installed.filter((addon) => addon.update_available).length;
  return (
    <div className="stack stack--3">
      <p className="t-muted">{t.installedSummary(installed.length, updates)}</p>
      {installed.length > 0 ? (
        <Card className="addons-installed">
          {installed.map((addon) => (
            <InstalledRow
              key={addon.upstream_key}
              addon={addon}
              onChanged={onChanged}
              onSignIn={onSignIn}
              focused={addon.upstream_key === focusKey}
            />
          ))}
        </Card>
      ) : null}
      {others.length > 0 ? (
        <Card className="addons-installed" data-testid="other-sign-ins">
          {others.map((upstream) => (
            <OtherSignInRow
              key={upstream.key}
              upstream={upstream}
              onChanged={onChanged}
              onSignIn={onSignIn}
            />
          ))}
        </Card>
      ) : null}
    </div>
  );
}

/** Issue 409: where palaia's official add-ons come from — loaded online
 * and signature-checked, or, when that failed, the last copy loaded online
 * or the one that came with this palaia version — and why. */
function CatalogStatus({
  catalog,
  onChecked,
}: {
  catalog: OfficialCatalogStatus;
  onChecked: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const locale = useLocale();
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const date = shortDate(catalog.generated_at, locale);

  async function checkAgain() {
    setChecking(true);
    setError(null);
    try {
      await api.refreshMarketCatalog();
      onChecked();
    } catch (err: unknown) {
      setError(describeApiError(err));
    } finally {
      setChecking(false);
    }
  }

  const heldBack =
    catalog.held_back.length > 0 ? <p>{t.catalogHeldBack(catalog.held_back.join(", "))}</p> : null;

  if (catalog.ok) {
    return (
      <>
        <p className="t-muted" data-testid="catalog-status">
          {catalog.source === "online" ? t.catalogOnline(date) : t.catalogBundledCurrent(date)}
        </p>
        {heldBack ? (
          <Callout tone="info" title={t.catalogHeldBackTitle}>
            {heldBack}
          </Callout>
        ) : null}
      </>
    );
  }
  return (
    <Callout
      tone="warn"
      title={t.catalogFailedTitle}
      actions={
        <Button size="sm" onClick={() => void checkAgain()} loading={checking}>
          {t.catalogCheckAgain}
        </Button>
      }
    >
      <p>{catalog.source === "saved" ? t.catalogSaved(date) : t.catalogBundled(date)}</p>
      {heldBack}
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
      {catalog.problem ? (
        <Disclosure summary={t.forAdmin}>
          <p>{catalog.problem}</p>
        </Disclosure>
      ) : null}
    </Callout>
  );
}

function BrowseView({
  initialOpenId,
  profiles,
  onInstalled,
  installedIds,
  onManage,
}: {
  initialOpenId: string | null;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
  /** Entry ids installed here (issue 1219). */
  installedIds: Set<string>;
  onManage: (entryId: string) => void;
}) {
  const t = useMessages(marketplaceMessages);
  const locale = useLocale();
  // Issue 1224: installed while this list is open — marked, but kept where
  // it was rather than jumping to the end under the owner's pointer.
  const [installedHere, setInstalledHere] = useState<ReadonlySet<string>>(new Set());
  const listedLast = (entry: MarketEntry) =>
    installedIds.has(entry.id) && !installedHere.has(entry.id);
  // The add-on MCP App's "Install and connect" deep-links here instead of
  // installing anything itself (MASTERPLAN §5.7).
  const [openId, setOpenId] = useState<string | null>(initialOpenId);
  const [query, setQuery] = useState("");
  const [entries, setEntries] = useState<MarketEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [stale, setStale] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [catalog, setCatalog] = useState<OfficialCatalogStatus | null>(null);

  // Issue 384: one request per pause in typing, not per keystroke — and the
  // previous one is cancelled, so a slow answer for a shorter query can
  // never overwrite the results of the query actually on screen.
  const debouncedQuery = useDebouncedValue(query, SEARCH_DEBOUNCE_MS);
  useEffect(() => {
    const controller = new AbortController();
    api
      .searchMarket(debouncedQuery, undefined, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setEntries(result.entries);
        setError(null);
        setStale(result.stale);
        setNotes(result.notes ?? {});
        setCatalog(result.catalog ?? null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(describeApiError(err));
      });
    return () => controller.abort();
  }, [debouncedQuery, attempt]);

  // The deep-linked entry might not be in the current results at all (a
  // reviewed entry reached from outside any query) — fetch it once and fold
  // it in, so its install panel (already open) has something real to show.
  useEffect(() => {
    if (!openId || entries === null || entries.some((e) => e.id === openId)) return;
    api
      .getMarketEntry(openId)
      .then((entry) => setEntries((prev) => [entry, ...(prev ?? [])]))
      .catch(() => {
        // The linked entry no longer exists; the list says nothing matched.
      });
  }, [openId, entries]);

  return (
    <div className="stack stack--4">
      <div className="addons-filters">
        <label className="searchbox">
          <SearchIcon className="icon icon--sm" />
          <input
            aria-label={t.searchLabel}
            placeholder={t.searchLabel}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
      </div>

      {catalog ? (
        <CatalogStatus catalog={catalog} onChecked={() => setAttempt((n) => n + 1)} />
      ) : null}

      {stale ? (
        <Callout tone="warn" title={t.staleTitle}>
          {t.staleText}
        </Callout>
      ) : null}

      {/* What Browse offers and how to add a tool it does not list. Issue 409:
          the hub's note on a missing reviewed index stays for whoever runs
          the server. */}
      <Callout
        tone="info"
        title={t.offerTitle}
        actions={
          <>
            <Link to="/apps">{t.manageLink}</Link>
            <a href={docsUrl("/marketplace/", locale)} target="_blank" rel="noreferrer">
              {t.learnMore}
            </a>
          </>
        }
      >
        <p>{notes.curated && !stale ? t.offerOfficial : t.offerIndex}</p>
        <p>{t.addByHand}</p>
        {notes.curated && !stale ? (
          <Disclosure summary={t.forAdmin}>
            <p>{plain(notes.curated)}</p>
          </Disclosure>
        ) : null}
      </Callout>

      {entries === null ? (
        error ? (
          <ErrorState
            title={t.loadErrorTitle}
            details={error}
            onRetry={() => {
              setError(null);
              setAttempt((n) => n + 1);
            }}
          >
            {t.loadErrorText}
          </ErrorState>
        ) : (
          <LoadingState label={t.loading} />
        )
      ) : error ? (
        <ErrorState
          title={t.searchErrorTitle}
          details={error}
          onRetry={() => {
            setError(null);
            setAttempt((n) => n + 1);
          }}
        />
      ) : entries.length === 0 ? (
        <EmptyState mark={<MarketplaceIcon className="icon icon--xl" />} title={t.noMatchTitle}>
          {t.noMatchText}
        </EmptyState>
      ) : (
        <div className="stack stack--3">
          {[
            // What is not installed yet first; the installed ones follow, marked.
            ...entries.filter((entry) => !listedLast(entry)),
            ...entries.filter(listedLast),
          ].map((entry) => (
            <EntryCard
              key={entry.id}
              entry={entry}
              installed={installedIds.has(entry.id)}
              onManage={() => onManage(entry.id)}
              open={openId === entry.id}
              onToggle={() => setOpenId((current) => (current === entry.id ? null : entry.id))}
              profiles={profiles}
              onInstalled={(addon) => {
                setOpenId(null);
                setInstalledHere((current) => new Set(current).add(entry.id));
                onInstalled(addon);
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export function Marketplace() {
  const t = useMessages(marketplaceMessages);
  const [params, setParams] = useSearchParams();
  const installId = params.get("install");
  const view: View = installId || params.get("view") === "browse" ? "browse" : "installed";
  // Issue 1224: the installed add-on to show, from Browse's "Manage" or a
  // deep link to an add-on that is installed already.
  const focusKey = view === "installed" ? params.get("addon") : null;
  const [profiles, setProfiles] = useState<GatewayProfile[]>([]);
  const [installed, setInstalled] = useState<InstalledAddon[] | null>(null);
  const [installedError, setInstalledError] = useState<string | null>(null);
  const [upstreams, setUpstreams] = useState<GatewayUpstream[]>([]);
  const [signInFor, setSignInFor] = useState<SignInTarget | null>(null);
  const toast = useToast();

  const setView = useCallback(
    (next: View, focus?: string) => {
      setParams(
        (prev) => {
          const updated = new URLSearchParams(prev);
          updated.delete("install");
          updated.delete("addon");
          if (next === "browse") updated.set("view", "browse");
          else updated.delete("view");
          if (next === "installed" && focus) updated.set("addon", focus);
          return updated;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const refreshInstalled = useCallback(() => {
    api
      .listInstalledAddons()
      .then((list) => {
        setInstalled(list);
        setInstalledError(null);
      })
      .catch((err: unknown) => setInstalledError(describeApiError(err)));
    // SPEC-706: a server connected by hand that uses a sign-in is signed in
    // here too, though Browse did not install it.
    api
      .listGatewayUpstreams()
      .then((list) => setUpstreams(list.filter((upstream) => upstream.sign_in)))
      .catch(() => setUpstreams([]));
  }, []);

  // The service's sign-in page came back here (SPEC-706): say so once.
  const signedIn = params.get("signed_in");
  useEffect(() => {
    if (!signedIn) return;
    toast.show(t.signedInBackToast);
    setParams(
      (prev) => {
        const updated = new URLSearchParams(prev);
        updated.delete("signed_in");
        return updated;
      },
      { replace: true },
    );
  }, [signedIn, setParams, toast, t.signedInBackToast]);

  const onInstalled = useCallback(
    (addon: InstalledAddon) => {
      refreshInstalled();
      if (needsSignIn(addon.sign_in)) {
        setView("installed");
        setSignInFor({
          upstreamKey: addon.upstream_key,
          name: addon.name,
          signIn: addon.sign_in ?? null,
        });
      }
    },
    [refreshInstalled, setView],
  );

  const manage = useCallback(
    (entryId: string) => {
      const addon = (installed ?? []).find((item) => item.entry_id === entryId);
      setView("installed", addon?.upstream_key);
    },
    [installed, setView],
  );

  // Issue 1224: "Install and connect" for an add-on installed already opens
  // that add-on, decided once against the list as the page first loads it,
  // so installing from the same link stays on Browse.
  const deepLinkChecked = useRef(false);
  useEffect(() => {
    if (deepLinkChecked.current || !installId || installed === null) return;
    deepLinkChecked.current = true;
    if (installed.some((addon) => addon.entry_id === installId)) manage(installId);
  }, [installId, installed, manage]);

  const installedKeys = new Set((installed ?? []).map((addon) => addon.upstream_key));
  const others = upstreams.filter((upstream) => !installedKeys.has(upstream.key));

  useEffect(() => {
    api
      .listGatewayProfiles()
      .then(setProfiles)
      .catch(() => setProfiles([]));
    refreshInstalled();
  }, [refreshInstalled]);

  const updates = (installed ?? []).filter((addon) => addon.update_available).length;

  return (
    <div className="stack">
      <PageHeader title={t.title} description={t.description} />
      <Tabs<View>
        label={t.title}
        idPrefix="addons"
        value={view}
        onChange={setView}
        items={[
          { id: "installed", label: t.tabInstalled, count: updates || undefined },
          { id: "browse", label: t.tabBrowse },
        ]}
      />
      <TabPanel idPrefix="addons" id={view}>
        {view === "installed" ? (
          <InstalledView
            installed={installed}
            others={installed === null ? [] : others}
            error={installedError}
            onRetry={() => {
              setInstalledError(null);
              refreshInstalled();
            }}
            onChanged={refreshInstalled}
            onBrowse={() => setView("browse")}
            onSignIn={setSignInFor}
            focusKey={focusKey}
          />
        ) : (
          <BrowseView
            key={installId ?? "browse"}
            initialOpenId={installId}
            profiles={profiles}
            onInstalled={onInstalled}
            installedIds={new Set((installed ?? []).map((addon) => addon.entry_id))}
            onManage={manage}
          />
        )}
      </TabPanel>
      {signInFor ? (
        <SignInDialog
          key={signInFor.upstreamKey}
          target={signInFor}
          onClose={() => {
            setSignInFor(null);
            refreshInstalled();
          }}
          onSignedIn={() => {
            setSignInFor(null);
            refreshInstalled();
          }}
        />
      ) : null}
    </div>
  );
}
