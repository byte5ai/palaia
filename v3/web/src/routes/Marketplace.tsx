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
 * install panel (where it runs or connects to, what it needs, and a warning
 * for what palaia has not reviewed — always shown before `POST …/install` can succeed: the hub refuses one without a fresh
 * consent token) and, for `remote`/`container` entries, a form for the
 * settings the entry's `config_schema` requires; the others are changed after
 * the install. A `skill`/`mcpb`/`plugin` entry is set
 * up in the AI app itself, so this page only lists it and hands off.
 *
 * An installed add-on's settings change in place (issue 844): its
 * "Settings" action opens the same form, filled with its plain values; a
 * secret shows only that a value is saved, and is replaced or removed.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardFoot,
  CardHeader,
  ConfigSchemaForm,
  ConfirmDialog,
  Disclosure,
  EmptyState,
  ErrorState,
  IconButton,
  LabeledInput,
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
import {
  configDefaults,
  installValues,
  missingRequiredFields,
  neededFields,
  optionSecrets,
} from "../lib/configSchema";
import type {
  AddonRoute,
  GatewayProfile,
  GatewayUpstream,
  HiddenMarketEntry,
  AddonMemory,
  InstalledAddon,
  KeptAddonData,
  MarketConfigSchema,
  MarketEntry,
  MarketEntryKind,
  PlanPreview,
  OfficialCatalogStatus,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { docsUrl } from "../lib/docs";
import { describeApiError } from "../lib/errors";
import { memorySize, shortDate } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { SEARCH_DEBOUNCE_MS, useDebouncedValue } from "../lib/useDebouncedValue";
import {
  CloseIcon,
  MarketplaceIcon,
  SearchIcon,
  SettingsIcon,
  TrashIcon,
} from "../shell/icons";
import { SignInControls, SignInDialog, SignInState } from "./AddonSignIn";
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

/** Two letters that stand for an add-on. Not a logo: palaia shows no
 * third-party marks (system.md §1.5). */
function monogram(name: string): string {
  const words = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  if (words.length === 0) return "+";
  const letters = words.length > 1 ? words[0]![0]! + words[1]![0]! : words[0]!.slice(0, 2);
  return letters.charAt(0).toUpperCase() + letters.charAt(1);
}

function AddonMark({ name }: { name: string }) {
  return (
    <span className="monogram" aria-hidden="true">
      {monogram(name)}
    </span>
  );
}

/** Whether palaia reviewed this listing: only ever its official add-ons. */
function isReviewed(entry: MarketEntry): boolean {
  return entry.verified && entry.provenance === "official";
}

/** Where an entry comes from, only when that is not palaia: its own add-ons
 * are the normal case and carry no mark (owner decision 2026-12-28). */
function OriginPill({ entry }: { entry: MarketEntry }) {
  const t = useMessages(marketplaceMessages);
  if (isReviewed(entry)) return null;
  return (
    <StatusPill tone="neutral">
      {entry.provenance === "manual" ? t.originManual : t.originList}
    </StatusPill>
  );
}

/** Said before anything runs that palaia has not reviewed. */
function NotReviewed({ entry }: { entry: MarketEntry }) {
  const t = useMessages(marketplaceMessages);
  if (isReviewed(entry)) return null;
  return (
    <Callout tone="warn" title={t.notReviewedTitle}>
      {entry.provenance === "manual" ? t.addedByYou : t.notReviewedListed}
    </Callout>
  );
}

/** The host of an address, for the plain "connects to" line. */
function hostOf(url: string): string {
  try {
    return new URL(url).host || url;
  } catch {
    return url;
  }
}

/** The form values to keep when another plan replaces the one shown: no
 * secret typed for the old one is carried over (rc16 review: a key typed for
 * one address must not go to another), nor a value the new form has no field
 * for, nor one the card does not show, whose old default would replace the new
 * one unseen; the new form's defaults fill in. */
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
  const declared = next.config_schema?.properties ?? {};
  const asked = new Set([...neededFields(next.config_schema), ...keyFields(next)]);
  const kept = Object.fromEntries(
    Object.entries(values).filter(
      ([key]) =>
        key in declared && asked.has(key) && (previous === null || !secret.has(key)),
    ),
  );
  return { ...configDefaults(next.config_schema), ...kept };
}

/** The keys a remote add-on may ask for, when it asks for several and requires
 * none. The one filled in at the install is the one its server gets; afterwards
 * palaia cannot tell which it is, so they are asked for now. */
function keyFields(plan: PlanPreview): string[] {
  if (plan.kind === "container") return [];
  const secrets = Object.entries(plan.config_schema?.properties ?? {})
    .filter(([, prop]) => prop.type === "secret")
    .map(([key]) => key);
  const required = plan.config_schema?.required ?? [];
  if (secrets.length < 2 || secrets.some((key) => required.includes(key))) return [];
  // A key that belongs to a choice is typed in the list of the choices.
  const lists = Object.entries(plan.config_schema?.properties ?? {})
    .filter(([, prop]) =>
      (prop.options ?? []).some((option) =>
        optionSecrets(option).some((key) => secrets.includes(key)),
      ),
    )
    .map(([key]) => key);
  return [...secrets, ...lists];
}

/** The tool sets an install starts with: the standard one, where there is
 * one. */
function defaultProfiles(profiles: GatewayProfile[]): Set<string> {
  return new Set(profiles.some((p) => p.path === "default") ? ["default"] : []);
}

/** What the hub says when it refuses an install: `plan_changed` means there is
 * another plan to decide on; anything else leaves the plan on screen as it is
 * (rc24 review M2). */
function isPlanChanged(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    err.status === 409 &&
    (err.body as { code?: unknown } | null)?.code === "plan_changed"
  );
}

function InstallPanel({
  entry,
  plan,
  onPlan,
  profiles,
  onInstalled,
}: {
  entry: MarketEntry;
  /** Issue 349, ADR-008 and the rc16 review: everything shown about what
   * would be installed — the address or the exact version (digest), the
   * access it gets and the settings form — comes from the hub's plan, and the
   * consent is bound to that plan. The card holds it, so that its title, its
   * mark and this panel always show the same one (rc24 review B11 and 8);
   * `null` while there is none. */
  plan: PlanPreview | null;
  onPlan: (plan: PlanPreview | null) => void;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
}) {
  const t = useMessages(marketplaceMessages);
  const toast = useToast();
  const [config, setConfig] = useState<ConfigFormValues>({});
  // Codex review 2026-12-23: the tool sets may arrive after the panel
  // opened (a deep link). Until the owner picks, the selection follows them.
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const selectedProfiles = picked ?? defaultProfiles(profiles);
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  // ADR-008: when what it would run changed, the new version or address is
  // shown.
  const [changed, setChanged] = useState(false);
  const needs = useMemoryNeeds(plan?.entry.container?.memory_mb);
  const schema = plan?.config_schema ?? null;
  const missing = missingRequiredFields(schema, config);

  // The plan shown last, also while a new one is loaded or could not be:
  // what was typed for it is never carried over to another.
  const lastPlan = useRef<PlanPreview | null>(null);
  const showPlan = useCallback(
    (next: PlanPreview) => {
      const previous = lastPlan.current;
      lastPlan.current = next;
      setConfig((values) => valuesForPlan(values, previous, next));
      onPlan(next);
    },
    [onPlan],
  );

  // rc24 review 8: an answer counts only for the question asked last by this
  // panel. Asking again, or closing the panel, makes every earlier one void.
  const asked = useRef(0);
  const ask = useCallback(() => {
    const mine = ++asked.current;
    return () => asked.current === mine;
  }, []);

  const loadPlan = useCallback(
    (counts: () => boolean) =>
      api
        .getMarketPlan(entry.id)
        .then((next) => {
          if (counts()) showPlan(next);
        })
        .catch((err: unknown) => {
          if (counts()) setPlanError(describeApiError(err));
        }),
    [entry.id, showPlan],
  );

  useEffect(() => {
    void loadPlan(ask());
    return () => {
      ask();
      onPlan(null);
    };
  }, [loadPlan, ask, onPlan]);

  function toggleProfile(path: string, on: boolean) {
    const next = new Set(selectedProfiles);
    if (on) next.add(path);
    else next.delete(path);
    setPicked(next);
  }

  async function refreshPlan(counts: () => boolean) {
    onPlan(null);
    setPlanError(null);
    await loadPlan(counts);
  }

  async function install() {
    if (!plan) return;
    const counts = ask();
    setInstalling(true);
    setError(null);
    try {
      const consent = await api.issueMarketConsent(entry.id);
      // Closed meanwhile: nothing is installed for a panel that is gone.
      if (!counts()) return;
      // rc16 review: the consent is bound to what the hub would install now.
      // If that is not what this panel showed — another address, another
      // version, other access or settings — show the new plan and let the
      // person decide again instead of installing it unseen.
      if (consent.preview.plan_hash !== plan.plan_hash) {
        showPlan(consent.preview);
        setChanged(true);
        setError(t.planChanged);
        return;
      }
      const addon = await api.installMarketEntry(entry.id, {
        consent_token: consent.token,
        // The hash leaves defaults out: one the card does not show may have
        // changed, and the current one counts.
        config: installValues(
          consent.preview.config_schema,
          valuesForPlan(config, null, consent.preview),
        ),
        profiles: [...selectedProfiles],
      });
      // Codex review 2026-12-23: say only what is true now — signed in,
      // given to a tool set, running.
      toast.show(
        needsSignIn(addon.sign_in)
          ? t.installedSignInToast(addon.name)
          : addon.profiles.length === 0
            ? t.installedNoToolSetToast(addon.name)
            : !addon.up
              ? t.installedStartingToast(addon.name)
              : Object.keys(addon.config_schema?.properties ?? {}).length > 0
                ? t.installedSettingsToast(addon.name)
                : t.installedToast(addon.name),
      );
      onInstalled(addon);
    } catch (err) {
      if (!counts()) return;
      if (isPlanChanged(err)) {
        // It changed between the consent and the install: same as above.
        setChanged(true);
        setError(t.planChanged);
        await refreshPlan(counts);
      } else {
        setError(describeApiError(err));
      }
    } finally {
      if (counts()) setInstalling(false);
    }
  }

  const reviewed = plan !== null && isReviewed(plan.entry);
  // Owner decision 2026-12-28: before the install only what the owner has to
  // know or fill in. Optional settings and tool sets are changed afterwards.
  const optionalKeys = plan ? keyFields(plan) : [];
  const asksFields =
    optionalKeys.length > 0 ||
    (schema?.required ?? []).some((key) => key in (schema?.properties ?? {}));
  const asksToolSet = profiles.length > 0 && defaultProfiles(profiles).size === 0;
  // ADR-008: the exact version or the whole address is shown when palaia has
  // not reviewed the entry, or when it changed under the owner's eyes.
  const exact = plan !== null && (changed || !reviewed);
  const hasBody = asksFields || asksToolSet || exact || error !== null;

  return (
    <>
      {hasBody ? (
        <CardBody className="stack stack--4">
          {plan ? <NotReviewed entry={plan.entry} /> : null}

          {plan?.kind === "container" && exact ? (
            <p className="t-sm">
              {t.exactVersion}{" "}
              <code className="addons-code" data-testid="install-version">
                {plan.image}
              </code>
            </p>
          ) : null}

          {plan && asksFields ? (
            <div className="addons-install__form">
              <ConfigSchemaForm
                schema={schema}
                values={config}
                onChange={setConfig}
                requiredOnly
                alsoShown={optionalKeys}
              />
            </div>
          ) : null}

          {asksToolSet ? (
            <fieldset className="stack stack--2 addons-install__sets">
              <legend className="field__label">{t.toolSets}</legend>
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
              {selectedProfiles.size === 0 ? (
                <p className="field__hint" role="status" data-testid="install-no-tool-set">
                  {t.noToolSetHint}
                </p>
              ) : null}
            </fieldset>
          ) : null}

          {error ? (
            <p className="field__error" role="alert">
              {error}
            </p>
          ) : null}
        </CardBody>
      ) : null}

      <CardFoot className="addons-install__foot">
        {planError ? (
          <p className="field__error addons-needs" role="alert">
            {t.cannotInstall(planError)}
          </p>
        ) : (
          <ul className="addons-needs">
            {plan ? (
              <>
                {plan.kind === "container" ? (
                  <li data-testid="install-plan">{t.runsHere}</li>
                ) : (
                  <li data-testid="install-target">
                    {t.connectsTo(exact ? (plan.url ?? "") : hostOf(plan.url ?? ""))}
                  </li>
                )}
                {plan.permissions.length > 0 ? (
                  <li data-testid="install-permissions">
                    {t.needsAccess(permissionWords(plan.permissions, t))}
                  </li>
                ) : null}
                {needs.size ? <li data-testid="install-memory">{needs.size}</li> : null}
                {needs.short ? (
                  <li className="addons-row__warn" data-testid="install-memory-short">
                    {needs.short}
                  </li>
                ) : null}
                {plan.sign_in ? <li data-testid="install-sign-in">{t.needsSignIn}</li> : null}
              </>
            ) : (
              <li>{entry.kind === "container" ? t.lookingUpVersion : t.lookingUpAddress}</li>
            )}
          </ul>
        )}
        {planError ? (
          <Button onClick={() => void refreshPlan(ask())}>{t.catalogCheckAgain}</Button>
        ) : (
          <Button
            variant="primary"
            onClick={() => void install()}
            loading={installing}
            disabled={missing.length > 0 || !plan}
          >
            {installing ? t.installing : t.installNow}
          </Button>
        )}
      </CardFoot>
    </>
  );
}

function EntryCard({
  entry: listed,
  open,
  onToggle,
  profiles,
  onInstalled,
  installed,
  onManage,
  onRemoved,
}: {
  entry: MarketEntry;
  open: boolean;
  onToggle: () => void;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
  /** Issue 1219: already installed here — marked, and managed under Installed. */
  installed: boolean;
  onManage: () => void;
  /** Issue 1286: a tool added by hand was removed, or is another one by now. */
  onRemoved: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const handedOff = HANDED_OFF_KINDS.includes(listed.kind);
  // While the install panel is open, the card says what its plan says.
  const [plan, setPlan] = useState<PlanPreview | null>(null);
  const entry = plan?.entry ?? listed;
  const publisher = publisherOf(entry);
  const official = entry.provenance === "official";
  // palaia's own container add-ons need no origin line, and what the owner
  // added says it in its pill and its description.
  const meta =
    entry.provenance === "manual"
      ? []
      : [
          official && entry.kind === "container" ? null : t[KIND_KEY[entry.kind]],
          official || !publisher ? null : t.byPublisher(publisher),
        ].filter(Boolean);
  // The listing shown, also while the open panel says what its plan says.
  const remove =
    listed.provenance === "manual" && listed.revision ? (
      <RemoveEntryButton entry={listed} revision={listed.revision} onChanged={onRemoved} />
    ) : null;

  return (
    <Card className="addons-entry">
      <CardHeader
        title={
          <span className="addons-title">
            <AddonMark name={entry.name} />
            {entry.name}
          </span>
        }
        description={entry.one_liner}
        actions={
          installed ? (
            <>
              <StatusPill tone="ok">{t.installedPill}</StatusPill>
              <Button size="sm" onClick={onManage}>
                {t.manage}
              </Button>
              {remove}
            </>
          ) : open ? (
            <>
              <OriginPill entry={entry} />
              {remove}
              <IconButton title={t.close} onClick={onToggle} aria-expanded="true">
                <CloseIcon className="icon" />
              </IconButton>
            </>
          ) : (
            <>
              <OriginPill entry={entry} />
              <Button size="sm" onClick={onToggle} aria-expanded="false">
                {handedOff ? t.setUp : t.install}
              </Button>
              {remove}
            </>
          )
        }
      />
      {meta.length > 0 ? (
        <p className="card__note addons-meta t-sm t-muted">{meta.join(" · ")}</p>
      ) : null}
      {!open || installed ? null : handedOff ? (
        <CardFoot className="addons-install__foot">
          <p className="addons-needs">{t.handedOff}</p>
          <LinkButton variant="primary" to="/apps">
            {t.goToApps}
          </LinkButton>
        </CardFoot>
      ) : (
        <InstallPanel
          entry={listed}
          plan={plan}
          onPlan={setPlan}
          profiles={profiles}
          onInstalled={onInstalled}
        />
      )}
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
  update: PendingUpdate;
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
    moved || !isReviewed(update.entry) || version === null || version === imageVersion(addon.installed_ref);
  const { kept, dropped, added, changed } = update.settings;
  const needs = useMemoryNeeds(update.entry.container?.memory_mb, addon.memory);
  const first = requiredFirst(addon, update);
  const mustSet = requiredNew(added, update.schema).filter((name) => !first.includes(name));
  return (
    <>
      {isReviewed(update.entry) ? null : (
        <p className="addons-row__actions" data-testid="update-origin">
          <span>{update.entry.name}</span>
          <OriginPill entry={update.entry} />
        </p>
      )}
      <NotReviewed entry={update.entry} />
      <p>{version ? t.updateIntro(addon.name, version) : t.updateIntroNoVersion(addon.name)}</p>
      <div data-testid="update-settings" className="stack stack--2">
        {kept.length > 0 && dropped.length === 0 && changed.length === 0 ? (
          <p>{t.updateKeepsAll}</p>
        ) : null}
        {first.length > 0 ? (
          <p role="alert">{t.updateNeedsFirst(settingTitles(first, update.schema))}</p>
        ) : null}
        {mustSet.length > 0 ? (
          <p>{t.updateNeedsSettings(settingTitles(mustSet, update.schema))}</p>
        ) : added.length > first.length ? (
          <p>{t.updateNewSettings}</p>
        ) : null}
        {dropped.length > 0 ? (
          <p>{t.updateDrops(settingTitles(dropped, addon.config_schema))}</p>
        ) : null}
        {changed.length > 0 ? (
          <p role="alert">{t.updateChanged(settingTitles(changed, update.schema, addon.config_schema))}</p>
        ) : null}
      </div>
      {needs.size ? <p data-testid="update-memory">{needs.size}</p> : null}
      {needs.short ? <p role="alert">{needs.short}</p> : null}
      {moved ? (
        <p role="alert" data-testid="update-source">
          {t.updateNewSource(now, before)}
        </p>
      ) : null}
      <Disclosure summary={t.technicalDetails} defaultOpen={showImage}>
        <p data-testid="update-permissions">
          {update.permissions.length === 0
            ? t.needsNothing
            : t.needsAccess(permissionWords(update.permissions, t))}
        </p>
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

/** Required settings without a value that the installed version's form has too
 * (issue 1314): the new version would stop without them, so the hub refuses the
 * update until the owner has entered them. */
function requiredFirst(addon: InstalledAddon, update: PendingUpdate): string[] {
  const had = new Set(
    Object.keys(addon.config_schema?.properties ?? {}).map((key) => key.toUpperCase()),
  );
  return requiredNew(update.settings.added, update.schema).filter((name) => had.has(name));
}

/** How the hub keeps each setting of a form, by its environment name. */
function settingKinds(schema: MarketConfigSchema | null): Map<string, "plain" | "secret" | "path"> {
  return new Map(
    Object.entries(schema?.properties ?? {}).map(([name, prop]) => [
      name.toUpperCase(),
      prop.type === "secret" ? "secret" : prop.format === "path" ? "path" : "plain",
    ]),
  );
}

/** What an update does with the settings an add-on was installed with
 * (rc16 review H4.2) — the rule the hub applies: a setting the new version
 * declares and keeps the same way carries over; one it no longer declares
 * is deleted; one it keeps differently needs a reinstall. */
function compareSettings(
  installed: Record<string, "plain" | "secret">,
  schema: MarketConfigSchema | null,
  before: MarketConfigSchema | null,
): SettingsChange {
  const declared = settingKinds(schema);
  const had = settingKinds(before);
  const change: SettingsChange = { kept: [], dropped: [], added: [], changed: [] };
  for (const [name, kind] of Object.entries(installed)) {
    const now = declared.get(name);
    if (now === undefined) change.dropped.push(name);
    else if (now === kind) change.kept.push(name);
    else change.changed.push(name);
  }
  for (const name of declared.keys()) {
    if (name in installed) continue;
    // Empty now, required next and kept another way: the installed version's
    // form would take a key as plain text (issue 1314).
    const turned = had.has(name) && had.get(name) !== declared.get(name);
    if (turned && requiredNew([name], schema).length > 0) change.changed.push(name);
    else change.added.push(name);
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
          saved={initial}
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

/** How often the page looks again while an add-on on this server is not up. */
const STARTING_POLL_MS = 10_000;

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

/** Issue 1351: how much memory an add-on may use, where its listing says so,
 * and a warning when the server has less than that left. */
function useMemoryNeeds(
  neededMb: number | null | undefined,
  now?: AddonMemory | null,
): { size: string | null; short: string | null } {
  const t = useMessages(marketplaceMessages);
  const locale = useLocale();
  const [free, setFree] = useState<number | null>(null);
  useEffect(() => {
    if (!neededMb) return;
    let cancelled = false;
    api
      .memoryUse()
      .then((use) => {
        if (!cancelled) setFree(use.server?.available ?? null);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [neededMb]);
  if (!neededMb) return { size: null, short: null };
  const needed = neededMb * 1024 * 1024;
  // An update takes the place of what runs now.
  const short = free !== null && free + (now?.used ?? 0) < needed;
  return {
    size: t.needsMemory(memorySize(needed, locale)),
    short: short ? t.serverShort(memorySize(free, locale)) : null,
  };
}

/** Issue 1350: what the add-on uses of its memory, and whether it ran out. */
function MemoryLine({ memory }: { memory: AddonMemory }) {
  const t = useMessages(marketplaceMessages);
  const locale = useLocale();
  const use = t.memoryRow(memorySize(memory.used, locale), memorySize(memory.limit, locale));
  return (
    <>
      <span
        className={memory.high ? "addons-row__warn" : "addons-row__line"}
        data-testid="addon-memory"
      >
        {memory.high ? `${use} · ${t.memoryHigh}` : use}
      </span>
      {memory.ran_out_at ? (
        <span className="addons-row__warn" data-testid="addon-ran-out">
          {t.memoryRanOut}
        </span>
      ) : null}
    </>
  );
}

/** The pending update the owner is looking at (ADR-008: the new version
 * runs only after the owner saw it and agreed). */
interface PendingUpdate {
  /** `null` once it was used: only a new preview can be agreed to. */
  token: string | null;
  /** The listing the new version comes from, as the preview names it. */
  entry: MarketEntry;
  image: string;
  permissions: string[];
  settings: SettingsChange;
  schema: MarketConfigSchema | null;
}

/** One row of the installed table: every row fills the same columns, so
 * states, versions and buttons stand under each other. What only some rows
 * have (a reason, a route, tool sets) goes under the name. */
function InstalledTableRow({
  mark,
  name,
  nameId,
  selected = false,
  notes,
  state,
  version,
  tools,
  buttons,
  settings,
  remove,
}: {
  mark: ReactNode;
  name: string;
  nameId?: string;
  selected?: boolean;
  notes?: ReactNode;
  state: ReactNode;
  version?: ReactNode;
  tools?: number | null;
  /** Buttons with a label. */
  buttons?: ReactNode;
  /** The gear and the bin keep their place when a row has none. */
  settings?: ReactNode;
  remove?: ReactNode;
}) {
  const t = useMessages(marketplaceMessages);
  return (
    <tr
      className={selected ? "table__row--selected" : undefined}
      aria-current={selected ? "true" : undefined}
    >
      <th scope="row">
        <span className="addons-title">
          {mark}
          <span className="addons-table__name">
            <span id={nameId}>{name}</span>
            {notes}
          </span>
        </span>
      </th>
      <td className="addons-table__state">{state}</td>
      <td className="addons-table__version" data-label={t.colVersion}>
        <span className="addons-table__value">{version ?? "–"}</span>
      </td>
      <td className="addons-table__tools" data-label={t.colTools}>
        <span className="addons-table__value">{typeof tools === "number" ? tools : "–"}</span>
      </td>
      <td className="table__action addons-table__actions">
        <span className="addons-row__actions">
          {buttons}
          <span className="addons-row__slot">{settings}</span>
          <span className="addons-row__slot">{remove}</span>
        </span>
      </td>
    </tr>
  );
}

function InstalledRow({
  addon,
  profiles,
  onChanged,
  onSignIn,
  focused,
}: {
  addon: InstalledAddon;
  profiles: GatewayProfile[];
  onChanged: () => void;
  onSignIn: (target: SignInTarget) => void;
  focused: boolean;
}) {
  const t = useMessages(marketplaceMessages);
  const titleId = `addon-${addon.upstream_key}`;
  useEffect(() => {
    if (focused) {
      document.getElementById(titleId)?.closest("tr")?.scrollIntoView?.({ block: "center" });
    }
  }, [focused, titleId]);
  const toast = useToast();
  const [busy, setBusy] = useState<"update" | "remove" | null>(null);
  // The installation the remove dialog shows (rc24 review M5): the row's key
  // stays when the add-on is removed and installed again elsewhere.
  const [removing, setRemoving] = useState<InstalledAddon | null>(null);
  const [deleteData, setDeleteData] = useState(false);
  const [editing, setEditing] = useState(false);
  const hasSettings = Object.keys(addon.config_schema?.properties ?? {}).length > 0;
  const route = useAddonRoute(addon);
  const [pendingUpdate, setPendingUpdate] = useState<PendingUpdate | null>(null);
  const [updateError, setUpdateError] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  // Counts the update dialogs: an answer for one closed since is dropped.
  const updateDialog = useRef(0);
  const keepsData = addon.kind === "container";
  const labels = new Map(profiles.map((profile) => [profile.path, profile.label ?? profile.path]));
  const onlyStandard = addon.profiles.length === 1 && addon.profiles[0] === "default";

  async function loadUpdate(): Promise<PendingUpdate> {
    // Everything shown comes from the one preview the consent is for.
    const consent = await api.issueMarketConsent(addon.entry_id);
    return {
      token: consent.token,
      entry: consent.preview.entry,
      image: consent.preview.image ?? "",
      permissions: consent.preview.permissions,
      settings: compareSettings(
        addon.settings,
        consent.preview.config_schema,
        addon.config_schema ?? null,
      ),
      schema: consent.preview.config_schema,
    };
  }

  async function reviewUpdate() {
    setBusy("update");
    setUpdateError(null);
    setPreviewError(null);
    try {
      setPendingUpdate(await loadUpdate());
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  function closeUpdate() {
    updateDialog.current += 1;
    setPendingUpdate(null);
    setUpdateError(null);
    setPreviewError(null);
  }

  /** A fresh preview and consent for the open dialog. Without one the dialog
   * stays, with both reasons, and its button asks again (rc24 review M9). */
  async function previewAgain() {
    const dialog = updateDialog.current;
    setBusy("update");
    setPreviewError(null);
    try {
      const next = await loadUpdate();
      if (dialog === updateDialog.current) setPendingUpdate(next);
    } catch (err) {
      if (dialog === updateDialog.current) setPreviewError(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  async function update() {
    if (!pendingUpdate) return;
    if (pendingUpdate.token === null) {
      await previewAgain();
      return;
    }
    const dialog = updateDialog.current;
    setBusy("update");
    setUpdateError(null);
    try {
      await api.updateInstalledAddon(addon.upstream_key, pendingUpdate.token);
      toast.show(t.updatedToast(addon.name));
      closeUpdate();
      onChanged();
    } catch (err) {
      if (dialog !== updateDialog.current) {
        // Closed meanwhile: say it, but do not open it again.
        toast.show(t.updateFailed(describeApiError(err)));
        return;
      }
      // Codex review 2026-12-23: the consent is used up. Keep the dialog
      // open with the reason, and ask for a fresh preview and consent, so
      // "Update" works again — or shows what changed.
      setUpdateError(describeApiError(err));
      setPendingUpdate({ ...pendingUpdate, token: null });
      await previewAgain();
    } finally {
      setBusy(null);
    }
  }

  async function uninstall() {
    if (!removing) return;
    setBusy("remove");
    try {
      await api.uninstallAddon(
        removing.upstream_key,
        removing.installed_at,
        keepsData && deleteData,
      );
      toast.show(
        keepsData && !deleteData ? t.removedKeptToast(addon.name) : t.removedToast(addon.name),
      );
      setRemoving(null);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
      if (isOutdated(err)) {
        setRemoving(null);
        onChanged();
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <InstalledTableRow
        mark={<AddonMark name={addon.name} />}
        name={addon.name}
        nameId={titleId}
        selected={focused}
        notes={
          <>
            {addon.up || needsSignIn(addon.sign_in) ? null : (
              <span className="addons-row__line" data-testid="addon-reason">
                {addon.status}
              </span>
            )}
            {route && route.route !== "direct" ? <RouteLine route={route} /> : null}
            {addon.memory ? <MemoryLine memory={addon.memory} /> : null}
            {addon.profiles.length === 0 ? (
              <span className="addons-row__warn" data-testid="addon-no-tool-set">
                {t.noToolSetRow}
              </span>
            ) : !onlyStandard ? (
              <span className="addons-row__line" data-testid="addon-tool-sets">
                {t.usedBy(addon.profiles.map((path) => labels.get(path) ?? path).join(", "))}
              </span>
            ) : null}
          </>
        }
        state={
          needsSignIn(addon.sign_in) ? (
            <SignInState signIn={addon.sign_in ?? null} />
          ) : (
            <StatusPill tone={addon.up ? "ok" : "error"}>
              {addon.up ? t.running : t.notRunning}
            </StatusPill>
          )
        }
        version={
          <>
            {(addon.kind === "container" ? imageVersion(addon.installed_ref) : null) ?? "–"}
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
          </>
        }
        tools={addon.up ? addon.tool_count : null}
        buttons={
          <>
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
          </>
        }
        settings={
          hasSettings ? (
            <IconButton
              title={t.settingsTitle(addon.name)}
              onClick={() => setEditing(true)}
              disabled={busy !== null}
            >
              <SettingsIcon className="icon" />
            </IconButton>
          ) : null
        }
        remove={
          <IconButton
            title={t.removeOf(addon.name)}
            className="iconbtn--danger"
            onClick={() => {
              setDeleteData(false);
              setRemoving(addon);
            }}
            disabled={busy !== null}
          >
            <TrashIcon className="icon" />
          </IconButton>
        }
      />
      <ConfirmDialog
        open={pendingUpdate !== null}
        onCancel={closeUpdate}
        onConfirm={() => void update()}
        title={t.updateTitle(addon.name)}
        confirmLabel={
          pendingUpdate?.token === null && busy === null ? t.catalogCheckAgain : t.updateConfirm
        }
        busy={busy === "update"}
        confirmDisabled={
          pendingUpdate !== null &&
          pendingUpdate.token !== null &&
          (pendingUpdate.settings.changed.length > 0 ||
            requiredFirst(addon, pendingUpdate).length > 0)
        }
      >
        {pendingUpdate ? <UpdateSummary addon={addon} update={pendingUpdate} t={t} /> : null}
        {updateError ? (
          <p className="field__error" role="alert" data-testid="update-error">
            {t.updateFailed(updateError)}
          </p>
        ) : null}
        {previewError ? (
          <p className="field__error" role="alert" data-testid="update-preview-error">
            {t.updatePreviewFailed(previewError)}
          </p>
        ) : null}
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
        open={removing !== null}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void uninstall()}
        title={t.removeTitle(addon.name)}
        confirmLabel={keepsData && deleteData ? t.removeWithDataConfirm : t.removeConfirm}
        destructive
        busy={busy === "remove"}
      >
        <div className="stack stack--3" data-testid="remove-dialog">
          <p>{t.removeText}</p>
          {keepsData ? (
            <>
              <p>{t.removeKeepsData(addon.data_note || t.dataGeneric)}</p>
              <label className="checkrow">
                <input
                  type="checkbox"
                  checked={deleteData}
                  onChange={(event) => setDeleteData(event.target.checked)}
                />
                <span>{t.removeDeleteData(addon.data_note || t.dataGeneric)}</span>
              </label>
            </>
          ) : null}
        </div>
      </ConfirmDialog>
    </>
  );
}

/** The hub's answer that what the dialog showed is not there any more, or is
 * something else by now: the list is read again before the owner decides. */
function isOutdated(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 409);
}

/** The data a removed add-on left on this server, kept for a later
 * install (owner decision 2026-12-23: removing keeps the data unless the
 * owner chooses otherwise). */
function KeptDataRow({ kept, onChanged }: { kept: KeptAddonData; onChanged: () => void }) {
  const t = useMessages(marketplaceMessages);
  const locale = useLocale();
  const toast = useToast();
  // The removal the dialog shows: the add-on may be installed and removed
  // again while it is open (rc24 review M5).
  const [confirming, setConfirming] = useState<KeptAddonData | null>(null);
  const [busy, setBusy] = useState(false);

  async function remove() {
    if (!confirming) return;
    setBusy(true);
    try {
      await api.deleteKeptAddonData(confirming.addon_key, confirming.removal_id);
      toast.show(t.keptDeletedToast(confirming.name));
      setConfirming(null);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
      if (isOutdated(err)) {
        setConfirming(null);
        onChanged();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ListRow
        icon={<AddonMark name={kept.name} />}
        title={kept.name}
        description={
          kept.entry_id
            ? t.keptSince(shortDate(new Date(kept.removed_at * 1000).toISOString(), locale))
            : t.keptUnknown
        }
        trailing={
          <span className="addons-row__actions">
            {kept.entry_id ? (
              <LinkButton size="sm" to={`/add-ons?install=${encodeURIComponent(kept.entry_id)}`}>
                {t.installAgain}
              </LinkButton>
            ) : null}
            <IconButton
              title={t.keptDeleteOf(kept.name)}
              className="iconbtn--danger"
              onClick={() => setConfirming(kept)}
              disabled={busy}
            >
              <TrashIcon className="icon" />
            </IconButton>
          </span>
        }
      />
      <ConfirmDialog
        open={confirming !== null}
        onCancel={() => setConfirming(null)}
        onConfirm={() => void remove()}
        title={t.keptDeleteTitle(kept.name)}
        confirmLabel={t.keptDeleteConfirm}
        destructive
        busy={busy}
      >
        <p>{t.keptDeleteText}</p>
      </ConfirmDialog>
    </>
  );
}

/** Removes the entry of a tool added by hand, after asking. An add-on installed
 * from it stays installed. */
function RemoveEntryButton({
  entry,
  revision,
  onChanged,
}: {
  entry: MarketEntry;
  revision: string;
  /** It is gone, or it is not the one shown any more. */
  onChanged: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const toast = useToast();
  // The entry the dialog shows, as for kept data.
  const [confirming, setConfirming] = useState<{
    entry: MarketEntry;
    revision: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  async function remove() {
    if (!confirming) return;
    setBusy(true);
    try {
      await api.removeManualMarketEntry(confirming.entry.id, confirming.revision);
      toast.show(t.entryRemovedToast(confirming.entry.name));
      setConfirming(null);
      onChanged();
    } catch (err) {
      toast.show(describeApiError(err));
      if (isOutdated(err)) {
        setConfirming(null);
        onChanged();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <IconButton
        title={t.removeOf(entry.name)}
        className="iconbtn--danger"
        onClick={() => setConfirming({ entry, revision })}
        disabled={busy}
      >
        <TrashIcon className="icon" />
      </IconButton>
      <ConfirmDialog
        open={confirming !== null}
        onCancel={() => setConfirming(null)}
        onConfirm={() => void remove()}
        title={t.removeTitle(confirming?.entry.name ?? entry.name)}
        confirmLabel={t.entryRemoveConfirm}
        destructive
        busy={busy}
      >
        <p>{t.entryRemoveText}</p>
      </ConfirmDialog>
    </>
  );
}

/** A tool the owner added by hand whose id a listed add-on uses by now:
 * Browse offers that add-on, and this one can only be removed (rc24 review M8). */
function HiddenEntryRow({
  hidden,
  onChanged,
}: {
  hidden: HiddenMarketEntry;
  onChanged: () => void;
}) {
  const t = useMessages(marketplaceMessages);
  const { entry } = hidden;
  return (
    <ListRow
      icon={<AddonMark name={entry.name} />}
      title={entry.name}
      description={t.hiddenBecause(hidden.hidden_by, entry.source.value)}
      trailing={
        <RemoveEntryButton entry={entry} revision={hidden.revision} onChanged={onChanged} />
      }
    />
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
    <InstalledTableRow
      mark={<AddonMark name={upstream.display_name} />}
      name={upstream.display_name}
      notes={
        needsSignIn(upstream.sign_in) && upstream.sign_in?.detail ? (
          <span className="addons-row__line">{upstream.sign_in.detail}</span>
        ) : null
      }
      state={
        needsSignIn(upstream.sign_in) ? (
          <SignInState signIn={upstream.sign_in ?? null} />
        ) : (
          <StatusPill tone={upstream.up ? "ok" : "error"}>
            {upstream.up ? t.running : t.notRunning}
          </StatusPill>
        )
      }
      tools={upstream.up ? upstream.tools?.length : null}
      buttons={
        <SignInControls
          target={{
            upstreamKey: upstream.key,
            name: upstream.display_name,
            signIn: upstream.sign_in ?? null,
          }}
          onSignIn={onSignIn}
          onChanged={onChanged}
        />
      }
    />
  );
}

function InstalledView({
  installed,
  others,
  kept,
  profiles,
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
  /** Data removed add-ons left on this server. */
  kept: KeptAddonData[];
  profiles: GatewayProfile[];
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
  const keptData =
    kept.length > 0 ? (
      <section className="stack stack--2 addons-kept" aria-labelledby="addons-kept">
        <h2 className="t-title-2" id="addons-kept">
          {t.keptTitle}
        </h2>
        <p className="t-sm t-muted">{t.keptText}</p>
        <Card className="addons-installed" data-testid="kept-data">
          {kept.map((item) => (
            <KeptDataRow key={item.addon_key} kept={item} onChanged={onChanged} />
          ))}
        </Card>
      </section>
    ) : null;
  if (installed.length === 0 && others.length === 0) {
    return (
      <div className="stack stack--4">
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
        {keptData}
      </div>
    );
  }
  const updates = installed.filter((addon) => addon.update_available).length;
  return (
    <div className="stack stack--3">
      {/* Codex review 2026-12-23: a failed refresh says so instead of
          leaving an old "Running" on screen as if it were current. */}
      {error ? (
        <Callout
          tone="warn"
          title={t.refreshFailedTitle}
          actions={
            <Button size="sm" onClick={onRetry}>
              {t.catalogCheckAgain}
            </Button>
          }
        >
          <p>{t.refreshFailedText}</p>
        </Callout>
      ) : null}
      <Card>
        <div className="table-wrap">
          <table className="table table--flush addons-table">
            <caption className="sr-only">{t.tabInstalled}</caption>
            <thead>
              <tr>
                <th scope="col">{t.colAddon}</th>
                <th scope="col">{t.colStatus}</th>
                <th scope="col">{t.colVersion}</th>
                <th scope="col" className="addons-table__tools">
                  {t.colTools}
                </th>
                <th scope="col">
                  <span className="sr-only">{t.colActions}</span>
                </th>
              </tr>
            </thead>
            {installed.length > 0 ? (
              <tbody>
                <tr className="table__group">
                  <th colSpan={5} scope="rowgroup">
                    {t.groupAddons} · {installed.length}
                    {updates > 0 ? (
                      <span className="addons-table__updates">{t.updatesSummary(updates)}</span>
                    ) : null}
                  </th>
                </tr>
                {installed.map((addon) => (
                  <InstalledRow
                    key={addon.upstream_key}
                    addon={addon}
                    profiles={profiles}
                    onChanged={onChanged}
                    onSignIn={onSignIn}
                    focused={addon.upstream_key === focusKey}
                  />
                ))}
              </tbody>
            ) : null}
            {others.length > 0 ? (
              <tbody data-testid="other-sign-ins">
                <tr className="table__group">
                  <th colSpan={5} scope="rowgroup">
                    {t.groupOthers} · {others.length}
                  </th>
                </tr>
                {others.map((upstream) => (
                  <OtherSignInRow
                    key={upstream.key}
                    upstream={upstream}
                    onChanged={onChanged}
                    onSignIn={onSignIn}
                  />
                ))}
              </tbody>
            ) : null}
          </table>
        </div>
      </Card>
      {keptData}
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

  // A current catalog needs no line of its own (review 2026-12-23): only
  // what the owner should know about shows.
  if (catalog.ok) {
    return heldBack ? (
      <Callout tone="info" title={t.catalogHeldBackTitle}>
        {heldBack}
      </Callout>
    ) : null;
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

/** A tool added by hand: its name and the address of its MCP server
 * (SPEC-303 manual entries), then installed like any other add-on. */
function AddToolDialog({
  open,
  onClose,
  onAdded,
}: {
  open: boolean;
  onClose: () => void;
  onAdded: (entry: MarketEntry) => void;
}) {
  const t = useMessages(marketplaceMessages);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  let host = "";
  try {
    host = /^https:\/\//.test(url.trim()) ? new URL(url.trim()).host : "";
  } catch {
    host = "";
  }
  const slug = name
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const entry = await api.createManualMarketEntry({
        id: `manual.${slug}`,
        name: name.trim(),
        one_liner: t.addedByYouLine(host),
        kind: "remote",
        source: { type: "url", value: url.trim() },
        maintainer: host,
      });
      // The list names its revision, which removing it takes (issue 1286).
      const listed = await api
        .searchMarket("", "manual")
        .then((result) => result.entries.find((item) => item.id === entry.id))
        .catch(() => undefined);
      setName("");
      setUrl("");
      onAdded(listed ?? entry);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      open={open}
      onCancel={onClose}
      onConfirm={() => void add()}
      title={t.addToolTitle}
      confirmLabel={t.addToolConfirm}
      busy={busy}
      confirmDisabled={!slug || !host}
    >
      <div className="stack stack--3" data-testid="add-tool">
        <p>{t.addToolText}</p>
        <LabeledInput
          label={t.addToolName}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <LabeledInput
          label={t.addToolUrl}
          hint={t.addToolUrlHint}
          type="url"
          inputMode="url"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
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

function BrowseView({
  initialOpenId,
  profiles,
  onInstalled,
  onCatalogChecked,
  installedIds,
  onManage,
}: {
  initialOpenId: string | null;
  profiles: GatewayProfile[];
  onInstalled: (addon: InstalledAddon) => void;
  /** The catalog was loaded again: it may have updates for what is installed. */
  onCatalogChecked: () => void;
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
  // Every entry seen so far: the one whose install panel is open stays on
  // screen while the search changes, so what the owner typed into it is not
  // lost (Codex review 2026-12-23).
  const [known, setKnown] = useState<Record<string, MarketEntry>>({});
  const [query, setQuery] = useState("");
  const [entries, setEntries] = useState<MarketEntry[] | null>(null);
  const [hidden, setHidden] = useState<HiddenMarketEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [stale, setStale] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [catalog, setCatalog] = useState<OfficialCatalogStatus | null>(null);
  const [adding, setAdding] = useState(false);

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
        setHidden(result.hidden ?? []);
        setKnown((prev) => ({
          ...prev,
          ...Object.fromEntries(result.entries.map((entry) => [entry.id, entry])),
        }));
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

  // The deep-linked entry might not be in the list (an entry reached from
  // outside any query): fetch it once, for the link only — not for an entry
  // the owner opened and a search then left out (Codex review 2026-12-23).
  const [linked, setLinked] = useState<MarketEntry | null>(null);
  const linkListed = initialOpenId !== null && (entries ?? []).some((e) => e.id === initialOpenId);
  const deepLinkFetched = useRef(false);
  useEffect(() => {
    if (deepLinkFetched.current || !initialOpenId || entries === null || linkListed) return;
    deepLinkFetched.current = true;
    api
      .getMarketEntry(initialOpenId)
      .then(setLinked)
      .catch(() => {
        // The linked entry no longer exists; the list says nothing matched.
      });
  }, [initialOpenId, entries, linkListed]);

  const pinned = openId === null ? null : (known[openId] ?? (linked?.id === openId ? linked : null));
  const shown =
    entries === null
      ? null
      : pinned && openId === pinned.id && !entries.some((e) => e.id === pinned.id)
        ? [pinned, ...entries]
        : entries;

  /** Issue 1286: gone from the list at once, also where its open panel kept it
   * on screen; the list is read again for what the server has now. */
  function forget(entryId: string) {
    setOpenId((current) => (current === entryId ? null : current));
    setKnown((prev) => Object.fromEntries(Object.entries(prev).filter(([id]) => id !== entryId)));
    setEntries((prev) => prev?.filter((entry) => entry.id !== entryId) ?? prev);
    setAttempt((n) => n + 1);
  }

  function toggle(entry: MarketEntry) {
    setOpenId((current) => (current === entry.id ? null : entry.id));
  }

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
        <Button onClick={() => setAdding(true)}>{t.addTool}</Button>
      </div>

      <p className="t-sm t-muted" data-testid="browse-intro">
        {notes.curated && !stale ? t.offerOfficial : t.offerIndex}{" "}
        <a href={docsUrl("/marketplace/", locale)} target="_blank" rel="noreferrer">
          {t.learnMore}
        </a>
      </p>

      {catalog ? (
        <CatalogStatus
          catalog={catalog}
          onChecked={() => {
            setAttempt((n) => n + 1);
            onCatalogChecked();
          }}
        />
      ) : null}

      {stale ? (
        <Callout tone="warn" title={t.staleTitle}>
          {t.staleText}
        </Callout>
      ) : null}

      {shown === null ? (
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
      ) : shown.length === 0 ? (
        <EmptyState
          mark={<MarketplaceIcon className="icon icon--xl" />}
          title={t.noMatchTitle}
          actions={<Button onClick={() => setAdding(true)}>{t.addTool}</Button>}
        >
          {t.noMatchText}
        </EmptyState>
      ) : (
        <div className="stack stack--3">
          {[
            // What is not installed yet first; the installed ones follow, marked.
            ...shown.filter((entry) => !listedLast(entry)),
            ...shown.filter(listedLast),
          ].map((entry) => (
            <EntryCard
              key={entry.id}
              entry={entry}
              installed={installedIds.has(entry.id)}
              onManage={() => onManage(entry.id)}
              onRemoved={() => forget(entry.id)}
              open={openId === entry.id}
              onToggle={() => toggle(entry)}
              profiles={profiles}
              onInstalled={(addon) => {
                // A panel opened meanwhile for another add-on stays open.
                setOpenId((current) => (current === entry.id ? null : current));
                setInstalledHere((current) => new Set(current).add(entry.id));
                onInstalled(addon);
              }}
            />
          ))}
        </div>
      )}

      {hidden.length > 0 && !error ? (
        <section className="stack stack--2" aria-labelledby="addons-hidden">
          <h2 className="t-title-2" id="addons-hidden">
            {t.hiddenTitle}
          </h2>
          <p className="t-sm t-muted">{t.hiddenText}</p>
          <Card className="addons-installed" data-testid="hidden-entries">
            {hidden.map((item) => (
              <HiddenEntryRow
                key={item.entry.id}
                hidden={item}
                onChanged={() => setAttempt((n) => n + 1)}
              />
            ))}
          </Card>
        </section>
      ) : null}

      {/* Issue 409: the hub's note on a missing reviewed index stays for
          whoever runs the server, at the end and folded. */}
      {notes.curated && !stale ? (
        <Disclosure summary={t.forAdmin}>
          <p className="t-sm">{plain(notes.curated)}</p>
        </Disclosure>
      ) : null}

      <AddToolDialog
        open={adding}
        onClose={() => setAdding(false)}
        onAdded={(entry) => {
          setAdding(false);
          setEntries((prev) => [entry, ...(prev ?? []).filter((e) => e.id !== entry.id)]);
          setKnown((prev) => ({ ...prev, [entry.id]: entry }));
          setOpenId(entry.id);
        }}
      />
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
  const [kept, setKept] = useState<KeptAddonData[]>([]);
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
    // here too, though Browse did not install it. A failed refresh keeps
    // the rows already shown (Codex review 2026-12-23).
    api
      .listGatewayUpstreams()
      .then((list) => setUpstreams(list.filter((upstream) => upstream.sign_in)))
      .catch(() => undefined);
    api
      .listKeptAddonData()
      .then(setKept)
      .catch(() => undefined);
  }, []);

  // The service's sign-in page came back here (SPEC-706): say once what
  // the hub reports now, not what it should be (Codex review 2026-12-23).
  const signedIn = params.get("signed_in");
  useEffect(() => {
    if (!signedIn) return;
    api
      .getUpstreamSignIn(signedIn)
      .then((state) =>
        toast.show(state.state === "signed_in" ? t.signedInBackToast : t.signInUnfinishedToast),
      )
      .catch(() => toast.show(t.signInUnfinishedToast));
    setParams(
      (prev) => {
        const updated = new URLSearchParams(prev);
        updated.delete("signed_in");
        return updated;
      },
      { replace: true },
    );
  }, [signedIn, setParams, toast, t.signedInBackToast, t.signInUnfinishedToast]);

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

  // An add-on on this server that does not run yet connects by itself, for
  // example after a restore: its card says so without a reload.
  const starting = (installed ?? []).some((addon) => addon.kind === "container" && !addon.up);
  useEffect(() => {
    if (!starting) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      api
        .listInstalledAddons()
        .then((list) => {
          if (!cancelled) setInstalled(list);
        })
        .catch(() => undefined);
    }, STARTING_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [starting]);

  // On Installed the table itself says which add-ons have an update; beside
  // the open tab's name the number would read as how many are installed.
  const updates =
    view === "browse" ? (installed ?? []).filter((addon) => addon.update_available).length : 0;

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
            kept={kept}
            profiles={profiles}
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
            onCatalogChecked={refreshInstalled}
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
