/**
 * Settings › Advanced (SPEC-305, issues 570 and 571): tool sets and tool
 * names — the settings most setups never need.
 *
 * A tool set (a `gateway.profiles` entry in config.yaml) is a named address that
 * limits which memories and add-ons an AI app sees: "Codex gets the work
 * memory only; Claude Desktop gets everything". Everything here reads and
 * writes SPEC-301's REST surface (`/api/gateway/profiles`,
 * `/api/gateway/vaults`) — no second write path of its own.
 */
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import {
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  Disclosure,
  ErrorState,
  IconButton,
  InlineEmpty,
  LabeledInput,
  ListRow,
  LoadingState,
  NameInput,
  PageHeader,
  StatusPill,
  Switch,
  useToast,
} from "../components";
import type {
  GatewayProfile,
  GatewayTool,
  GatewayUpstream,
  GatewayVaultIdentity,
  VaultSummary,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { nearbyCode } from "../lib/clipboard";
import { describeApiError } from "../lib/errors";
import { isGeneratedDescription } from "../lib/description";
import { useMessages } from "../lib/i18n";
import { copyAndTell } from "../lib/useCopy";
import { CopyIcon, EditIcon, TrashIcon } from "../shell/icons";
import { toolProfilesMessages } from "./ToolProfiles.messages";
import "./settings.css";

// The eight base actions every memory's tool family carries, and the only
// ones a rename applies to (`palaia_hub.gateway.vault_protocol.
// MEMORY_TOOL_ACTIONS`) — a closed, versioned set the server treats as stable.
const RENAMEABLE_ACTIONS = [
  "search",
  "read",
  "write",
  "edit",
  "move",
  "delete",
  "list",
  "recent_activity",
] as const;

type Text = ReturnType<typeof useMessages<(typeof toolProfilesMessages.byLocale)["en"]>>;

function stashCopy(t: Text) {
  return { title: t.stashTitle, description: t.stashDescription };
}

/** Issue 463: the flag, with what it does and does not grant. */
function telegramCopy(t: Text) {
  return { title: t.telegramTitle, description: t.telegramDescription };
}

function routingCopy(t: Text) {
  return { title: t.routingTitle, description: t.routingDescription };
}

/** Mirrors `palaia_hub.gateway.naming.sanitize_tool_name` for an inline
 * preview only — the server's own answer after a save is authoritative. */
function previewSanitize(raw: string): string {
  let value = raw.replace(/[^a-zA-Z0-9_]+/g, "_").replace(/^_+|_+$/g, "");
  if (/^[0-9]/.test(value)) value = `t_${value}`;
  return value || "tool";
}

function toggled(set: Set<string>, key: string, on: boolean): Set<string> {
  const next = new Set(set);
  if (on) next.add(key);
  else next.delete(key);
  return next;
}

/** A switch with its title and one line, inside a form. */
function SwitchSetting({
  id,
  title,
  description,
  checked,
  onChange,
}: {
  id: string;
  title: string;
  description: string;
  checked: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <ListRow
      setting
      labelId={id}
      title={title}
      description={description}
      trailing={<Switch checked={checked} onChange={onChange} labelledBy={id} />}
    />
  );
}

/** A list a form offers as choices. One that did not load says so and can be
 * asked for again; it never looks like "there is none" (issue 1376). */
interface Loaded<T> {
  /** `null` until the first answer. */
  items: T[] | null;
  error: string | null;
  retry: () => void;
}

function useLoaded<T>(load: () => Promise<T[]>): Loaded<T> {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const retry = useCallback(() => {
    load()
      .then((list) => {
        setItems(list);
        setError(null);
      })
      .catch((err) => setError(describeApiError(err)));
  }, [load]);
  return useMemo(() => ({ items, error, retry }), [items, error, retry]);
}

/** What stands in for the choices until they are there; `null` once they are. */
function notLoaded<T>(list: Loaded<T>, failed: string, loading: string): ReactNode {
  if (list.items !== null) return null;
  if (list.error === null) return <LoadingState label={loading} lines={1} />;
  return <ErrorState title={failed} details={list.error} onRetry={list.retry} />;
}

const loadVaultIdentities = () => api.listGatewayVaults();
const loadVaults = () => api.listVaults();
const loadUpstreams = () => api.listGatewayUpstreams();

function MemoryChoices({
  vaults,
  selected,
  onToggle,
}: {
  vaults: Loaded<VaultSummary>;
  selected: Set<string>;
  onToggle: (key: string, on: boolean) => void;
}) {
  const t = useMessages(toolProfilesMessages);
  if (vaults.items === null) return notLoaded(vaults, t.memoriesFailed, t.loadingChoices);
  if (vaults.items.length === 0) return <p className="t-sm t-muted">{t.noMemories}</p>;
  return (
    <div className="stack stack--2">
      {vaults.items.map((vault) => (
        <label key={vault.key} className="checkrow">
          <input
            type="checkbox"
            checked={selected.has(vault.key)}
            onChange={(event) => onToggle(vault.key, event.target.checked)}
          />
          <span className="t-sm">{vault.key}</span>
          {isGeneratedDescription(vault.purpose, vault.key) ? null : (
            <span className="t-sm t-muted">{vault.purpose}</span>
          )}
        </label>
      ))}
    </div>
  );
}

/** Add-ons (installed from Add-ons, or added by hand) a tool set can use. */
function AddonChoices({
  upstreams,
  selected,
  onToggle,
}: {
  upstreams: Loaded<GatewayUpstream>;
  selected: Set<string>;
  onToggle: (key: string, on: boolean) => void;
}) {
  const t = useMessages(toolProfilesMessages);
  if (upstreams.items === null) return notLoaded(upstreams, t.addonsFailed, t.loadingChoices);
  if (upstreams.items.length === 0) return <p className="t-sm t-muted">{t.noAddons}</p>;
  return (
    <div className="stack stack--2">
      {upstreams.items.map((upstream) => (
        <label key={upstream.key} className="checkrow">
          <input
            type="checkbox"
            checked={selected.has(upstream.key)}
            onChange={(event) => onToggle(upstream.key, event.target.checked)}
          />
          <span className="t-sm">{upstream.display_name}</span>
          <StatusPill tone={upstream.up ? "ok" : "warn"}>
            {upstream.up ? t.working : t.notResponding}
          </StatusPill>
        </label>
      ))}
    </div>
  );
}

function ToolVisibilityList({
  tools,
  hidden,
  onToggle,
}: {
  tools: GatewayTool[];
  hidden: Set<string>;
  onToggle: (name: string, visible: boolean) => void;
}) {
  const t = useMessages(toolProfilesMessages);
  if (tools.length === 0) return <p className="t-sm t-muted">{t.noTools}</p>;
  return (
    <div className="stack stack--2">
      {tools.map((tool) => (
        <label key={tool.name} className="checkrow">
          <input
            type="checkbox"
            checked={!hidden.has(tool.name)}
            onChange={(event) => onToggle(tool.name, event.target.checked)}
          />
          <span className="stack stack--1">
            <span className="t-mono">{tool.name}</span>
            {tool.description ? (
              <span className="t-sm t-muted">{tool.description.split("\n")[0]}</span>
            ) : null}
          </span>
        </label>
      ))}
    </div>
  );
}

function ProfileEditForm({
  profile,
  vaults,
  upstreams,
  onSaved,
  onCancel,
  onDeleted,
}: {
  profile: GatewayProfile;
  vaults: Loaded<VaultSummary>;
  upstreams: Loaded<GatewayUpstream>;
  onSaved: () => void;
  onCancel: () => void;
  onDeleted: () => void;
}) {
  const t = useMessages(toolProfilesMessages);
  const toast = useToast();
  const [label, setLabel] = useState(profile.label ?? "");
  const [selectedVaults, setSelectedVaults] = useState(new Set(profile.vaults));
  const [selectedUpstreams, setSelectedUpstreams] = useState(new Set(profile.upstreams));
  const [stash, setStash] = useState(profile.stash);
  const [telegram, setTelegram] = useState(profile.telegram);
  const [semanticRouting, setSemanticRouting] = useState(profile.semantic_routing);
  const tools = useLoaded<GatewayTool>(
    useCallback(() => api.listGatewayProfileTools(profile.path), [profile.path]),
  );
  const [hidden, setHidden] = useState(new Set(profile.hidden_tools));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const address = `${origin}/mcp/${profile.path}`;

  const loadTools = tools.retry;
  useEffect(loadTools, [loadTools]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await api.updateGatewayProfile(profile.path, {
        label: label.trim() || null,
        vaults: [...selectedVaults],
        stash,
        telegram,
        hidden_tools: [...hidden],
        semantic_routing: semanticRouting,
        upstreams: [...selectedUpstreams],
      });
      toast.show(t.toolSaved(profile.label ?? profile.path));
      onSaved();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    setConfirmDelete(false);
    try {
      await api.deleteGatewayProfile(profile.path);
      toast.show(t.toolDeleted(profile.path));
      onDeleted();
    } catch (err) {
      setError(describeApiError(err));
    }
  }

  return (
    <div className="settings-form" data-testid={`tool-set-form-${profile.path}`}>
      <div className="stack stack--2">
        <span className="field__label">{t.address}</span>
        <div className="snippet snippet--wrap">
          <code>{address}</code>
          <IconButton
            title={t.copy}
            onClick={(e) =>
              void copyAndTell(toast, address, {
                copied: t.addressCopied,
                failed: t.copyFailed,
                select: nearbyCode(e.currentTarget),
              })
            }
          >
            <CopyIcon className="icon" />
          </IconButton>
        </div>
        <span className="field__hint">{t.addressHint}</span>
      </div>
      <LabeledInput
        label={t.displayName}
        optional
        placeholder={profile.path}
        hint={t.displayNameHint}
        value={label}
        onChange={(event) => setLabel(event.target.value)}
      />
      <div className="stack stack--2">
        <span className="field__label">{t.memoriesSee}</span>
        <MemoryChoices
          vaults={vaults}
          selected={selectedVaults}
          onToggle={(key, on) => setSelectedVaults((prev) => toggled(prev, key, on))}
        />
      </div>
      <div className="stack stack--2">
        <span className="field__label">{t.addonsUse}</span>
        <AddonChoices
          upstreams={upstreams}
          selected={selectedUpstreams}
          onToggle={(key, on) => setSelectedUpstreams((prev) => toggled(prev, key, on))}
        />
      </div>
      <div className="card card--flat">
        <SwitchSetting id={`stash-${profile.path}`} {...stashCopy(t)} checked={stash} onChange={setStash} />
        <SwitchSetting
          id={`telegram-${profile.path}`}
          {...telegramCopy(t)}
          checked={telegram}
          onChange={setTelegram}
        />
        <SwitchSetting
          id={`routing-${profile.path}`}
          {...routingCopy(t)}
          checked={semanticRouting}
          onChange={setSemanticRouting}
        />
      </div>
      <Disclosure summary={t.hideTools}>
        <p>{t.hideToolsText}</p>
        {tools.items === null ? (
          notLoaded(tools, t.toolsFailed, t.loadingTools)
        ) : (
          <ToolVisibilityList
            tools={tools.items}
            hidden={hidden}
            onToggle={(name, visible) => setHidden((prev) => toggled(prev, name, !visible))}
          />
        )}
      </Disclosure>
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button variant="primary" onClick={() => void save()} loading={saving}>
          {saving ? t.saving : t.save}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          {t.cancel}
        </Button>
        {/* The default set catches every AI app that chose none; palaia keeps it. */}
        {profile.path === "default" ? null : (
          <IconButton
            title={t.deleteToolSet}
            className="iconbtn--danger"
            onClick={() => setConfirmDelete(true)}
            disabled={saving}
          >
            <TrashIcon className="icon" />
          </IconButton>
        )}
      </div>
      <ConfirmDialog
        open={confirmDelete}
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void remove()}
        title={t.deleteTitle(profile.label ?? profile.path)}
        confirmLabel={t.deleteToolSet}
        destructive
      >
        <p>{t.deleteText}</p>
      </ConfirmDialog>
    </div>
  );
}

/** Who a tool set palaia manages is for. The two paths are the hub's own
 * (`gateway/config.py`: `CURATOR_PROFILE_PATH`, `CONSOLIDATION_PROFILE_PATH`);
 * every other managed one is an agent's. */
function managedNote(path: string, t: Text): string {
  if (path === "curator") return t.filingNote;
  if (path === "palaia.consolidation") return t.tidyingNote;
  return t.agentNote;
}

function ProfileRow({
  profile,
  vaults,
  upstreams,
  onChanged,
}: {
  profile: GatewayProfile;
  vaults: Loaded<VaultSummary>;
  upstreams: Loaded<GatewayUpstream>;
  onChanged: () => void;
}) {
  const t = useMessages(toolProfilesMessages);
  const [editing, setEditing] = useState(false);
  // What the tool set carries besides its memories, as plain words: these
  // are attributes, not states, so they are not pills.
  const extras = [
    profile.upstreams.length > 0 ? t.addonCount(profile.upstreams.length) : null,
    profile.semantic_routing ? t.toolSearch : null,
    profile.stash ? t.scratchpad : null,
    profile.telegram ? "Telegram" : null,
  ].filter(Boolean);

  return (
    <tbody data-testid={`tool-set-${profile.path}`}>
      <tr>
        <th scope="row">
          <span className="row row--wrap row--tight">
            {profile.label ?? profile.path}
            {profile.managed ? <StatusPill tone="info">{t.managedPill}</StatusPill> : null}
          </span>
        </th>
        <td>{profile.vaults.length === 0 ? t.none : profile.vaults.join(", ")}</td>
        <td className="table__secondary t-muted">{extras.length > 0 ? extras.join(" · ") : "–"}</td>
        <td className="table__secondary t-num">{t.toolCount(profile.tool_count)}</td>
        <td className="table__action">
          {profile.managed || editing ? null : (
            <IconButton
              title={t.edit}
              onClick={() => setEditing(true)}
              aria-label={t.editRow(profile.label ?? profile.path)}
            >
              <EditIcon className="icon" />
            </IconButton>
          )}
        </td>
      </tr>
      {profile.managed ? (
        <tr>
          <td colSpan={5} className="t-sm t-muted">
            {managedNote(profile.path, t)}
          </td>
        </tr>
      ) : null}
      {editing ? (
        <tr>
          <td colSpan={5} className="table__detail">
            <ProfileEditForm
              profile={profile}
              vaults={vaults}
              upstreams={upstreams}
              onSaved={() => {
                setEditing(false);
                onChanged();
              }}
              onCancel={() => setEditing(false)}
              onDeleted={() => {
                setEditing(false);
                onChanged();
              }}
            />
          </td>
        </tr>
      ) : null}
    </tbody>
  );
}

function CreateProfileDialog({
  open,
  onClose,
  vaults,
  upstreams,
  existingPaths,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  vaults: Loaded<VaultSummary>;
  upstreams: Loaded<GatewayUpstream>;
  existingPaths: Set<string>;
  onCreated: () => void;
}) {
  const t = useMessages(toolProfilesMessages);
  const toast = useToast();
  const [path, setPath] = useState("");
  const [label, setLabel] = useState("");
  const [selectedVaults, setSelectedVaults] = useState<Set<string>>(new Set());
  const [selectedUpstreams, setSelectedUpstreams] = useState<Set<string>>(new Set());
  const [stash, setStash] = useState(false);
  const [telegram, setTelegram] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cleanPath = path;
  const pathTaken = existingPaths.has(cleanPath);

  function reset() {
    setPath("");
    setLabel("");
    setSelectedVaults(new Set());
    setSelectedUpstreams(new Set());
    setStash(false);
    setTelegram(false);
    setError(null);
  }

  async function create() {
    if (!cleanPath || pathTaken) return;
    setCreating(true);
    setError(null);
    try {
      await api.createGatewayProfile({
        path: cleanPath,
        label: label.trim() || null,
        vaults: [...selectedVaults],
        stash,
        telegram,
        upstreams: [...selectedUpstreams],
      });
      toast.show(t.created(cleanPath));
      reset();
      onClose();
      onCreated();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setCreating(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="form"
      title={t.newToolSet}
      description={t.newDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={creating}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            onClick={() => void create()}
            disabled={!cleanPath || pathTaken}
            loading={creating}
          >
            {creating ? t.creating : t.createToolSet}
          </Button>
        </>
      }
    >
      <NameInput
        underscore max={64}
        label={t.addressName}
        placeholder="codex"
        hint={pathTaken ? undefined : t.addressNameHint(cleanPath || t.addressNameFallback)}
        error={pathTaken ? t.addressTaken : undefined}
        value={path}
        onValue={setPath}
      />
      <LabeledInput
        label={t.displayName}
        optional
        placeholder={cleanPath || "Codex"}
        value={label}
        onChange={(event) => setLabel(event.target.value)}
      />
      <div className="stack stack--2">
        <span className="field__label">{t.memories}</span>
        <MemoryChoices
          vaults={vaults}
          selected={selectedVaults}
          onToggle={(key, on) => setSelectedVaults((prev) => toggled(prev, key, on))}
        />
      </div>
      <div className="stack stack--2">
        <span className="field__label">{t.addons}</span>
        <AddonChoices
          upstreams={upstreams}
          selected={selectedUpstreams}
          onToggle={(key, on) => setSelectedUpstreams((prev) => toggled(prev, key, on))}
        />
      </div>
      <div className="card card--flat">
        <SwitchSetting id="new-stash" {...stashCopy(t)} checked={stash} onChange={setStash} />
        <SwitchSetting
          id="new-telegram"
          {...telegramCopy(t)}
          checked={telegram}
          onChange={setTelegram}
        />
      </div>
      {error ? <p className="field__error">{error}</p> : null}
    </Dialog>
  );
}

function VaultRenameRow({ vault, onSaved }: { vault: GatewayVaultIdentity; onSaved: () => void }) {
  const t = useMessages(toolProfilesMessages);
  const toast = useToast();
  const [draft, setDraft] = useState<Record<string, string>>(vault.tool_renames);
  const [saving, setSaving] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);

  function setValue(action: string, value: string) {
    setDraft((prev) => {
      const next = { ...prev };
      if (value.trim()) next[action] = value.trim();
      else delete next[action];
      return next;
    });
  }

  async function save() {
    setSaving(true);
    setWarning(null);
    try {
      const result = await api.updateGatewayVault(vault.key, { tool_renames: draft });
      if (result.sanitized.length > 0) {
        setWarning(
          result.sanitized
            .map((s) => t.invalidName(s.requested, s.applied))
            .join(" "),
        );
      }
      toast.show(t.namesSaved(vault.name));
      onSaved();
    } catch (err) {
      toast.show(t.namesFailed(describeApiError(err)));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Disclosure summary={vault.name}>
      <div className="stack stack--2">
        {RENAMEABLE_ACTIONS.map((action) => {
          const value = draft[action] ?? "";
          const preview = value ? previewSanitize(value) : action;
          return (
            <div key={action} className="row row--wrap">
              <input
                className="input input--mono input--short"
                aria-label={t.newNameFor(action)}
                placeholder={action}
                value={value}
                onChange={(event) => setValue(action, event.target.value)}
              />
              <span className="t-mono t-muted">
                → {vault.namespace}_{preview}
              </span>
            </div>
          );
        })}
      </div>
      {warning ? <p className="t-sm">{warning}</p> : null}
      <div>
        <Button size="sm" onClick={() => void save()} loading={saving}>
          {saving ? t.saving : t.saveNames}
        </Button>
      </div>
    </Disclosure>
  );
}

export function ToolProfiles() {
  const t = useMessages(toolProfilesMessages);
  const header = (
    <PageHeader
      title={t.title}
      description={t.description}
      back={{ to: "/settings", label: t.settings }}
    />
  );
  const [profiles, setProfiles] = useState<GatewayProfile[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const vaultIdentities = useLoaded<GatewayVaultIdentity>(loadVaultIdentities);
  const vaultSummaries = useLoaded<VaultSummary>(loadVaults);
  const upstreams = useLoaded<GatewayUpstream>(loadUpstreams);
  const [available, setAvailable] = useState(true);
  const [creating, setCreating] = useState(false);

  function refresh() {
    api
      .listGatewayProfiles()
      .then((list) => {
        setProfiles(list);
        setAvailable(true);
        setLoadError(null);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) setAvailable(false);
        else setLoadError(describeApiError(err));
      });
    vaultIdentities.retry();
    vaultSummaries.retry();
    upstreams.retry();
  }

  // Once: everything `refresh` calls is stable.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(refresh, []);

  if (!available) {
    return (
      <div className="stack narrow">
        {header}
        <Card>
          <CardHeader title={t.toolSets} />
          <InlineEmpty>{t.unavailable}</InlineEmpty>
        </Card>
      </div>
    );
  }

  const nonDefault = (profiles ?? []).filter((profile) => profile.path !== "default");

  return (
    <div className="stack narrow">
      {header}
      <Card>
        <CardHeader
          title={t.toolSets}
          description={t.toolSetsDescription}
          actions={
            <Button size="sm" onClick={() => setCreating(true)} disabled={profiles === null}>
              {t.newToolSet}
            </Button>
          }
        />
        {loadError && profiles === null ? (
          <div className="settings-body">
            <ErrorState title={t.loadFailed} details={loadError} onRetry={refresh} />
          </div>
        ) : profiles === null ? (
          <div className="settings-body">
            <LoadingState label={t.loadingSets} lines={2} />
          </div>
        ) : (
          <>
            {profiles.length > 0 ? (
              <div className="table-wrap">
                <table className="table table--flush">
                  <caption className="sr-only">{t.toolSets}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{t.colToolSet}</th>
                      <th scope="col">{t.colMemories}</th>
                      <th scope="col" className="table__secondary">
                        {t.colAlso}
                      </th>
                      <th scope="col" className="table__secondary">
                        {t.colTools}
                      </th>
                      <th scope="col">
                        <span className="sr-only">{t.colAction}</span>
                      </th>
                    </tr>
                  </thead>
                  {profiles.map((profile) => (
                    <ProfileRow
                      key={profile.path}
                      profile={profile}
                      vaults={vaultSummaries}
                      upstreams={upstreams}
                      onChanged={refresh}
                    />
                  ))}
                </table>
              </div>
            ) : null}
            {nonDefault.length === 0 ? (
              <InlineEmpty>{t.onlyDefault}</InlineEmpty>
            ) : null}
          </>
        )}
      </Card>

      {vaultIdentities.items?.length || (vaultIdentities.items === null && vaultIdentities.error) ? (
        <Card data-testid="tool-names">
          <CardHeader
            title={t.toolNames}
            description={t.toolNamesDescription}
          />
          <div className="settings-body">
            {notLoaded(vaultIdentities, t.toolNamesFailed, t.loadingChoices)}
            {vaultIdentities.items?.map((vault) => (
              <VaultRenameRow key={vault.key} vault={vault} onSaved={refresh} />
            ))}
          </div>
        </Card>
      ) : null}

      <CreateProfileDialog
        open={creating}
        onClose={() => setCreating(false)}
        vaults={vaultSummaries}
        upstreams={upstreams}
        existingPaths={new Set((profiles ?? []).map((p) => p.path))}
        onCreated={refresh}
      />
    </div>
  );
}
