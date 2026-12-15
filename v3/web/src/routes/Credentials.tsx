/**
 * Settings › Credentials (SPEC-705): API keys and tokens your AI apps and
 * devices can use without ever seeing them.
 *
 * The owner enters a credential's value here and nowhere else: the form is
 * write-only (the value is never shown again; replacing it is the only
 * edit), and no MCP tool takes or returns one. Where a credential may be
 * sent, who may use it, its rules and pausing are set here too — an AI app
 * can only prepare a credential's shape and link here.
 *
 * MASTERPLAN §4 rule 8: entering a credential is never an MCP App surface
 * (security-sensitive), so this is a dashboard screen.
 *
 * Only for a signed-in owner (SPEC-705 "Safety"): on a hub whose dashboard
 * asks nobody to sign in the hub answers 403, and the screen says why and
 * offers to turn sign-in on instead.
 *
 * Live via the hub's event stream: every `credential.used`/`credential.refused`
 * bumps `stream.credentialActivityCount`, which refetches the journal and the
 * daily counts.
 */
import { useEffect, useId, useMemo, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import type { Column } from "../components";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  Field,
  InlineEmpty,
  LabeledInput,
  ListRow,
  LoadingState,
  PageHeader,
  Segmented,
  SignInRequired,
  SwitchRow,
  Table,
  useToast,
} from "../components";
import type {
  Credential,
  CredentialGrant,
  CredentialJournalEntry,
  CredentialPreset,
  CredentialRuleInput,
  CredentialsOverview,
  GatewayProfile,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { docsUrl } from "../lib/docs";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { formatRelative } from "../lib/format";
import "./settings.css";

const DOCS_URL = docsUrl("/credentials/");

function splitList(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function credentialState(credential: Credential): { label: string; tone: "ok" | "warn" | "neutral" } {
  if (!credential.has_value) return { label: "Needs its value", tone: "warn" };
  if (credential.paused) return { label: "Paused", tone: "neutral" };
  if (credential.grants.length === 0) return { label: "Nobody may use it", tone: "warn" };
  return { label: "Ready", tone: "ok" };
}

const OUTCOME_TEXT: Record<string, string> = {
  not_granted: "not allowed for this caller",
  no_binding: "not an address it may be sent to",
  ambiguous: "more than one credential fits",
  rule_blocked: "blocked by a rule",
  daily_limit: "today's limit is used up",
  paused: "paused",
  too_large: "too large",
  upstream_unreachable: "the service did not answer",
  upstream_tls: "the service's certificate was not valid",
  no_value: "no value entered yet",
  not_found: "no such credential",
  unauthenticated: "the device is not signed in",
};

// ------------------------------------------------------------ create

function CreateCredential({
  overview,
  onCreated,
  onClose,
}: {
  overview: CredentialsOverview;
  onCreated: (credential: Credential) => void;
  onClose: () => void;
}) {
  const presets = overview.presets;
  const initial = presets.find((p) => p.id === "bearer") ?? presets[0];
  const [presetId, setPresetId] = useState(initial?.id ?? "");
  const preset: CredentialPreset | undefined = presets.find((p) => p.id === presetId);
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [hosts, setHosts] = useState((initial?.hosts ?? []).join(", "));
  const [header, setHeader] = useState(initial?.header ?? "");
  const [queryParam, setQueryParam] = useState(initial?.query_param ?? "");
  const [env, setEnv] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const choosePreset = (id: string) => {
    const next = presets.find((p) => p.id === id);
    setPresetId(id);
    setHosts((next?.hosts ?? []).join(", "));
    setHeader(next?.header ?? "");
    setQueryParam(next?.query_param ?? "");
    if (next?.id === "higgsfield" && !name) setName("higgsfield-api");
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCredential({
        name: name.trim(),
        preset: presetId,
        purpose: purpose.trim(),
        hosts: splitList(hosts),
        header_name: preset?.editable_header ? header.trim() : undefined,
        query_param: preset?.editable_query_param ? queryParam.trim() : undefined,
        env: preset?.editable_env ? splitList(env) : undefined,
      });
      onCreated(created);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title="Add a credential"
      description="You enter the key itself in the next step. It is never shown again."
      footer={
        <div className="row row--wrap">
          <Button variant="primary" loading={busy} onClick={() => void submit()} disabled={!name.trim() || !hosts.trim()}>
            Continue
          </Button>
          <Button variant="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      }
    >
      <div className="settings-form">
        <Field label="Kind">
          <Segmented
            ariaLabel="Kind of credential"
            options={presets.map((p) => ({ value: p.id, label: p.label }))}
            value={presetId}
            onChange={choosePreset}
          />
        </Field>
        {preset ? <p className="t-sm t-muted">{preset.description}</p> : null}
        <LabeledInput
          label="Name"
          placeholder="github"
          hint="Lowercase letters, digits and -. Agents use it to pick this credential. Can't be changed later."
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <LabeledInput
          label="What it is for"
          placeholder="Create and read GitHub issues"
          hint="Shown to your AI apps, so they pick the right one."
          value={purpose}
          onChange={(event) => setPurpose(event.target.value)}
        />
        <LabeledInput
          label="Where it may be sent"
          placeholder="api.github.com"
          hint="The exact address of the service, without https://. Several: separate with commas. It is never sent anywhere else."
          value={hosts}
          onChange={(event) => setHosts(event.target.value)}
        />
        {preset?.editable_header ? (
          <LabeledInput
            label="Header name"
            hint="The header the service expects the key in, as its documentation names it."
            value={header}
            onChange={(event) => setHeader(event.target.value)}
          />
        ) : null}
        {preset?.editable_query_param ? (
          <LabeledInput
            label="Query parameter name"
            hint="The name the service expects the key under in the address, as its documentation names it, like api_key in ?api_key=…"
            value={queryParam}
            onChange={(event) => setQueryParam(event.target.value)}
          />
        ) : null}
        {preset?.editable_env ? (
          <LabeledInput
            label="Environment variables"
            optional
            placeholder="GITHUB_TOKEN"
            hint="Where programs on your devices look for this key. They get a stand-in value; palaia puts the real key in on the way out."
            value={env}
            onChange={(event) => setEnv(event.target.value)}
          />
        ) : null}
        {error ? <p className="field__error">{error}</p> : null}
      </div>
    </Dialog>
  );
}

// ------------------------------------------------------------ value

function ValueForm({ credential, onSaved }: { credential: Credential; onSaved: (c: Credential) => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const complete = credential.fields.every((field) => (values[field.key] ?? "").length > 0);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const saved = await api.setCredentialValue(credential.name, values);
      setValues({});
      onSaved(saved);
      toast.show(credential.has_value ? "New value saved." : "Value saved.");
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="settings-form">
      <p className="t-sm t-muted">
        {credential.has_value && credential.value_set_at
          ? `Entered ${formatRelative(credential.value_set_at)}. It is never shown again; to change it, enter a new one.`
          : "Not entered yet. Paste it from the service's settings page; it is stored encrypted and never shown again."}
      </p>
      {credential.fields.map((field) => (
        <LabeledInput
          key={field.key}
          label={field.label}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={values[field.key] ?? ""}
          onChange={(event) => setValues((prev) => ({ ...prev, [field.key]: event.target.value }))}
        />
      ))}
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button variant="primary" loading={busy} disabled={!complete} onClick={() => void save()}>
          {credential.has_value ? "Replace value" : "Save value"}
        </Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------ grants

/** Every grant to an AI-app connection that does not count: the connection
 * is gone, or is not the one granted (a new generation under its path, or
 * a grant saved before palaia told connections apart). A connection whose
 * generation the hub cannot tell (its record is damaged) is left out:
 * granting again would not fix that. */
function grantsToRenew(
  credentials: Credential[],
  profiles: GatewayProfile[],
): { credential: string; connection: string }[] {
  const outdated = (grant: CredentialGrant) => {
    if (grant.kind !== "profile") return false;
    const profile = profiles.find((p) => p.path === grant.id);
    if (!profile) return true;
    return profile.generation != null && profile.generation !== (grant.generation ?? null);
  };
  return credentials.flatMap((credential) =>
    credential.grants
      .filter(outdated)
      .map((grant) => ({ credential: credential.name, connection: grant.id })),
  );
}

function GrantsForm({
  credential,
  overview,
  profiles,
  onSaved,
}: {
  credential: Credential;
  overview: CredentialsOverview;
  profiles: GatewayProfile[] | null;
  onSaved: (c: Credential) => void;
}) {
  const key = (grant: CredentialGrant) => `${grant.kind}:${grant.id}`;
  // Only grants this form can show start out chosen: a device that signed
  // out (or a connection that was deleted) would otherwise stay invisibly
  // selected and be sent back with every save. Connections are checked
  // only once their list has loaded, and only in the generation the grant
  // was given to: a connection deleted and created again under the same
  // path is a new one (SPEC-705).
  const shown = (grant: CredentialGrant) =>
    grant.kind === "device"
      ? overview.devices.some((d) => d.id === grant.id)
      : profiles === null ||
        profiles.some(
          (p) => p.path === grant.id && (p.generation ?? null) === (grant.generation ?? null),
        );
  // The generation a profile grant is sent with: the one this page shows.
  // The hub refuses it if the connection has since been deleted and created
  // again, so a page loaded before that cannot grant the new one.
  const generationOf = (path: string) =>
    profiles?.find((p) => p.path === path)?.generation ??
    credential.grants.find((g) => g.kind === "profile" && g.id === path)?.generation ??
    null;
  const [chosen, setChosen] = useState<Set<string>>(
    new Set(credential.grants.filter(shown).map(key)),
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const toggle = (id: string, on: boolean) =>
    setChosen((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const grants = [...chosen].map((item) => {
        const [kind, ...rest] = item.split(":");
        const id = rest.join(":");
        return kind === "profile"
          ? { kind: "profile" as const, id, generation: generationOf(id) }
          : { kind: kind as CredentialGrant["kind"], id };
      });
      onSaved(await api.setCredentialGrants(credential.name, grants));
      toast.show("Saved who may use it.");
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const choices = (
    kind: CredentialGrant["kind"],
    items: { id: string; label: string; detail?: string }[],
  ) =>
    items.map((item) => (
      <label key={`${kind}:${item.id}`} className="checkrow">
        <input
          type="checkbox"
          checked={chosen.has(`${kind}:${item.id}`)}
          onChange={(event) => toggle(`${kind}:${item.id}`, event.target.checked)}
        />
        <span>
          {item.label}
          {item.detail ? <span className="t-sm t-muted"> · {item.detail}</span> : null}
        </span>
      </label>
    ));

  return (
    <div className="settings-form">
      <p className="t-sm t-muted">
        Nobody may use a new credential until you choose. Those you pick can use it, but never see
        it.
      </p>
      <Field label="Devices" hint="Computers you signed in to palaia, for scripts and command-line tools.">
        <div className="stack stack--2">
          {overview.devices.length === 0 ? (
            <InlineEmpty>
              No device is signed in yet. <Link to="/settings/devices">Add a device</Link>.
            </InlineEmpty>
          ) : (
            choices(
              "device",
              overview.devices.map((d) => ({ id: d.id, label: d.name, detail: d.platform })),
            )
          )}
        </div>
      </Field>
      <Field label="AI app connections" hint="They get two tools: one to see this credential, one to call the service with it.">
        <div className="stack stack--2">
          {profiles === null || profiles.length === 0 ? (
            <InlineEmpty>No AI app connection yet.</InlineEmpty>
          ) : (
            choices(
              "profile",
              profiles
                .filter((p) => p.path !== "curator")
                .map((p) => ({ id: p.path, label: p.label ?? p.path })),
            )
          )}
        </div>
      </Field>
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button variant="primary" loading={busy} onClick={() => void save()}>
          Save
        </Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------ rules

const METHODS = ["*", "GET", "POST", "PUT", "PATCH", "DELETE"];

function RulesForm({ credential, onSaved }: { credential: Credential; onSaved: (c: Credential) => void }) {
  const [method, setMethod] = useState("*");
  const [path, setPath] = useState("/");
  const [action, setAction] = useState<CredentialRuleInput["action"]>("block");
  const [perDay, setPerDay] = useState("100");
  const [error, setError] = useState<string | null>(null);
  const methodId = useId();
  const toast = useToast();

  const current: CredentialRuleInput[] = credential.rules.map((r) => ({
    id: r.id,
    method: r.method,
    path_prefix: r.path_prefix,
    action: r.action,
    per_day: r.per_day,
  }));

  const save = async (rules: CredentialRuleInput[]) => {
    setError(null);
    try {
      onSaved(await api.setCredentialRules(credential.name, rules));
      toast.show("Rules saved.");
    } catch (err) {
      setError(describeApiError(err));
    }
  };

  const describe = (rule: Credential["rules"][number]) => {
    const what = `${rule.method === "*" ? "Any request" : rule.method} to ${rule.path_prefix}`;
    if (rule.action === "block") return `${what}: blocked`;
    if (rule.action === "limit") return `${what}: up to ${rule.per_day} a day (${rule.used_today} today)`;
    return `${what}: allowed`;
  };

  return (
    <div className="settings-form">
      <p className="t-sm t-muted">
        Without rules, every request to its addresses is allowed. The most specific rule decides.
      </p>
      {credential.rules.length === 0 ? (
        <InlineEmpty>No rules.</InlineEmpty>
      ) : (
        <div className="stack stack--2">
          {credential.rules.map((rule) => (
            <div key={rule.id} className="row row--wrap">
              <span className="grow">{describe(rule)}</span>
              <Button
                size="sm"
                variant="plain"
                onClick={() => void save(current.filter((r) => r.id !== rule.id))}
              >
                Remove
              </Button>
            </div>
          ))}
        </div>
      )}
      <div className="row row--wrap settings-row--top">
        <Field label="Request" controlId={methodId}>
          <select id={methodId} className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
            {METHODS.map((m) => (
              <option key={m} value={m}>
                {m === "*" ? "Any" : m}
              </option>
            ))}
          </select>
        </Field>
        <LabeledInput label="Path starts with" value={path} onChange={(e) => setPath(e.target.value)} />
      </div>
      <Segmented
        ariaLabel="What the rule does"
        options={[
          { value: "block", label: "Block" },
          { value: "limit", label: "Limit per day" },
          { value: "allow", label: "Allow" },
        ]}
        value={action}
        onChange={setAction}
      />
      {action === "limit" ? (
        <LabeledInput
          label="Requests per day"
          type="number"
          min={1}
          value={perDay}
          onChange={(e) => setPerDay(e.target.value)}
        />
      ) : null}
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button
          onClick={() =>
            void save([
              ...current,
              {
                method,
                path_prefix: path.trim() || "/",
                action,
                per_day: action === "limit" ? Number(perDay) : null,
              },
            ])
          }
        >
          Add rule
        </Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------ where

function WhereForm({ credential, onSaved }: { credential: Credential; onSaved: (c: Credential) => void }) {
  const [hosts, setHosts] = useState(credential.hosts.join(", "));
  const [queryParam, setQueryParam] = useState(credential.query_param ?? "");
  const [paths, setPaths] = useState(credential.path_prefixes.join(", "));
  const [privateNetwork, setPrivateNetwork] = useState(credential.private_network);
  const [purpose, setPurpose] = useState(credential.purpose);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  const save = async () => {
    setError(null);
    try {
      onSaved(
        await api.updateCredential(credential.name, {
          purpose: purpose.trim(),
          hosts: splitList(hosts),
          path_prefixes: splitList(paths),
          private_network: privateNetwork,
          query_param: credential.query_param !== null ? queryParam.trim() : undefined,
        }),
      );
      toast.show("Saved.");
    } catch (err) {
      setError(describeApiError(err));
    }
  };

  return (
    <div className="settings-form">
      <LabeledInput label="What it is for" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
      <LabeledInput
        label="Where it may be sent"
        hint="Exact addresses, separated by commas. Only over https."
        value={hosts}
        onChange={(e) => setHosts(e.target.value)}
      />
      <LabeledInput
        label="Only these paths"
        hint="/ means every path. For example /v1/ allows only addresses below /v1/."
        value={paths}
        onChange={(e) => setPaths(e.target.value)}
      />
      <SwitchRow
        label="The service runs on my own network"
        consequence={
          "Off, palaia never sends this key to an address on a private network (your home or " +
          "office network, a VPN or tailnet), even if the service's name points there. Turn it " +
          "on only for a service you run yourself."
        }
        checked={privateNetwork}
        onChange={setPrivateNetwork}
      />
      {credential.query_param !== null ? (
        <LabeledInput
          label="Query parameter name"
          hint="The key goes into this parameter of the address."
          value={queryParam}
          onChange={(e) => setQueryParam(e.target.value)}
        />
      ) : null}
      {credential.env.length > 0 ? (
        <Field label="Programs read it from" hint="On your devices these hold a stand-in, never the key.">
          <ul className="stack stack--1">
            {credential.env.map((e) => (
              <li key={e.name} className="t-mono t-sm">
                {e.name}={e.placeholder}
              </li>
            ))}
          </ul>
        </Field>
      ) : null}
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button onClick={() => void save()}>Save</Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------ one credential

function CredentialDetail({
  credential,
  overview,
  profiles,
  onChanged,
  onDeleted,
}: {
  credential: Credential;
  overview: CredentialsOverview;
  profiles: GatewayProfile[] | null;
  onChanged: (c: Credential) => void;
  onDeleted: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const toast = useToast();

  const setPaused = async (paused: boolean) => {
    try {
      onChanged(await api.setCredentialPaused(credential.name, paused));
    } catch (err) {
      toast.show(describeApiError(err));
    }
  };

  const remove = async () => {
    try {
      await api.deleteCredential(credential.name);
      setConfirming(false);
      onDeleted();
      toast.show(`Removed ${credential.name}.`);
    } catch (err) {
      toast.show(describeApiError(err));
    }
  };

  return (
    <div className="stack">
      <Card>
        <CardHeader title="The key" description="Write-only: you can replace it, never read it." />
        <div className="settings-body">
          <ValueForm credential={credential} onSaved={onChanged} />
        </div>
      </Card>
      <Card>
        <CardHeader title="Who may use it" />
        <div className="settings-body">
          <GrantsForm
            key={credential.updated_at}
            credential={credential}
            overview={overview}
            profiles={profiles}
            onSaved={onChanged}
          />
        </div>
      </Card>
      <Card>
        <CardHeader title="Rules" />
        <div className="settings-body">
          <RulesForm credential={credential} onSaved={onChanged} />
        </div>
      </Card>
      <Card>
        <CardHeader title="Where it goes" />
        <div className="settings-body">
          <WhereForm key={credential.updated_at} credential={credential} onSaved={onChanged} />
        </div>
      </Card>
      <Card>
        <div className="settings-body stack">
          <SwitchRow
            label="Paused"
            consequence="While paused, every request with it is refused. Nothing else changes."
            checked={credential.paused}
            onChange={(on) => void setPaused(on)}
          />
          <div className="row row--wrap">
            <Button variant="danger" onClick={() => setConfirming(true)}>
              Remove credential
            </Button>
          </div>
        </div>
      </Card>
      <ConfirmDialog
        open={confirming}
        onCancel={() => setConfirming(false)}
        onConfirm={() => void remove()}
        title={`Remove ${credential.name}?`}
        confirmLabel="Remove"
        destructive
      >
        Everything that uses it stops working. The key is deleted from palaia; it stays valid at
        the service until you revoke it there.
      </ConfirmDialog>
    </div>
  );
}

// ------------------------------------------------------------ journal

function Journal({ entries }: { entries: CredentialJournalEntry[] }) {
  const columns: Column<CredentialJournalEntry & { id: string }>[] = [
    { key: "when", header: "When", render: (e) => formatRelative(e.ts) },
    { key: "credential", header: "Credential", render: (e) => e.credential || "—" },
    {
      key: "who",
      header: "Who",
      render: (e) => (e.caller_kind === "device" ? `Device ${e.caller_name}` : e.caller_name),
    },
    {
      key: "request",
      header: "Request",
      render: (e) => (
        <span className="t-mono t-sm">
          {e.method} {e.host}
          {e.path}
        </span>
      ),
    },
    {
      key: "result",
      header: "Result",
      render: (e) =>
        e.outcome === "used" ? (
          <Badge variant={e.status !== null && e.status < 400 ? "ok" : "warn"}>{e.status}</Badge>
        ) : (
          <Badge variant="risk">{OUTCOME_TEXT[e.reason] ?? e.reason}</Badge>
        ),
    },
  ];
  if (entries.length === 0) return <InlineEmpty>Nothing used a credential yet.</InlineEmpty>;
  return (
    <Table
      caption="Recent uses of your credentials"
      columns={columns}
      rows={entries.map((e, index) => ({ ...e, id: `${e.ts}-${index}` }))}
    />
  );
}

// ------------------------------------------------------------ the screen

export function Credentials() {
  const stream = useOutletContext<EventStreamState | undefined>();
  const [params, setParams] = useSearchParams();
  const [overview, setOverview] = useState<CredentialsOverview | null | undefined>(undefined);
  // `null` until the list has loaded (or when it could not be loaded).
  const [profiles, setProfiles] = useState<GatewayProfile[] | null>(null);
  const [blocked, setBlocked] = useState(false);
  const [journal, setJournal] = useState<CredentialJournalEntry[]>([]);
  const [creating, setCreating] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const selected = params.get("credential");

  const [reloads, setReloads] = useState(0);
  const activity = stream?.credentialActivityCount ?? 0;

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.credentials(), api.credentialJournal(50)])
      .then(([next, entries]) => {
        if (cancelled) return;
        setOverview(next);
        setJournal(entries);
        setBlocked(false);
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setOverview(null);
        // 403: nobody is signed in to this dashboard — a state with a fix.
        if (err instanceof ApiError && err.status === 403) {
          setBlocked(true);
          setLoadError(null);
          return;
        }
        setLoadError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [activity, reloads]);

  useEffect(() => {
    let cancelled = false;
    api
      .listGatewayProfiles()
      .then((list) => {
        if (!cancelled) setProfiles(list);
      })
      .catch(() => {
        if (!cancelled) setProfiles(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const select = (name: string | null) => {
    const next = new URLSearchParams(params);
    if (name) next.set("credential", name);
    else next.delete("credential");
    setParams(next);
  };

  const replace = (changed: Credential) =>
    setOverview((prev) =>
      prev
        ? {
            ...prev,
            credentials: prev.credentials.some((c) => c.name === changed.name)
              ? prev.credentials.map((c) => (c.name === changed.name ? changed : c))
              : [...prev.credentials, changed],
          }
        : prev,
    );

  const current = useMemo(
    () => overview?.credentials.find((c) => c.name === selected) ?? null,
    [overview, selected],
  );

  // Issue 1058: grants to a connection that was deleted or created anew
  // since (the hub's start-up message names them) count no longer. Saving a
  // credential's "Who may use it" again drops them and grants afresh.
  const ungranted = useMemo(
    () => (overview && profiles ? grantsToRenew(overview.credentials, profiles) : []),
    [overview, profiles],
  );

  if (overview === undefined) return <LoadingState />;

  if (blocked) {
    return (
      <div className="stack narrow">
        <PageHeader
          title="Credentials"
          description="API keys and tokens your AI apps and devices can use without ever seeing them."
        />
        <SignInRequired
          testId="credentials-need-sign-in"
          title="Credentials need dashboard sign-in"
          reason="Who may use your API keys is decided here, so palaia only offers this after you sign in. Otherwise anyone on your network could change it."
        />
      </div>
    );
  }

  return (
    <div className="stack narrow">
      <PageHeader
        title="Credentials"
        description="API keys and tokens your AI apps and devices can use without ever seeing them."
        actions={
          overview ? (
            <Button variant="primary" onClick={() => setCreating(true)} disabled={!overview.backup_password_set}>
              Add a credential
            </Button>
          ) : null
        }
      />
      {loadError ? <Callout tone="error" title="Could not load your credentials">{loadError}</Callout> : null}
      {overview && !overview.backup_password_set ? (
        <Callout
          tone="warn"
          title="Set a backup password first"
          actions={
            <a className="btn" href={overview.backup_password_url}>
              Set a backup password
            </a>
          }
        >
          Once palaia keeps credentials, every backup is encrypted with this password, so a copied
          backup cannot give them away.
        </Callout>
      ) : null}
      {ungranted.length > 0 ? (
        <div data-testid="credentials-grant-again">
          <Callout tone="warn" role="status" title="Grant these credentials again">
            <p>
              They were granted to AI-app connections that were deleted or created anew since, so
              those connections cannot use them. Open each one, choose who may use it and save.
            </p>
            <ul>
              {ungranted.map(({ credential, connection }) => (
                <li key={`${credential} ${connection}`}>
                  <Link to={`?credential=${encodeURIComponent(credential)}`}>{credential}</Link>
                  {" → "}
                  {connection}
                </li>
              ))}
            </ul>
          </Callout>
        </div>
      ) : null}
      {overview ? (
        <Card>
          {overview.credentials.length === 0 ? (
            <div className="settings-body">
              <InlineEmpty>
                No credentials yet. Add the API key of a service once, and every AI app and device
                you allow can use it. <a href={DOCS_URL}>How it works</a>
              </InlineEmpty>
            </div>
          ) : (
            overview.credentials.map((credential) => {
              const state = credentialState(credential);
              return (
                <ListRow
                  key={credential.name}
                  onClick={() => select(credential.name === selected ? null : credential.name)}
                  selected={credential.name === selected}
                  title={credential.name}
                  description={`${credential.purpose ? `${credential.purpose} · ` : ""}${credential.hosts.join(", ")}`}
                  trailing={<Badge variant={state.tone === "ok" ? "ok" : state.tone === "warn" ? "warn" : "neutral"}>{state.label}</Badge>}
                />
              );
            })
          )}
        </Card>
      ) : null}
      {overview && current ? (
        <CredentialDetail
          key={current.name}
          credential={current}
          overview={overview}
          profiles={profiles}
          onChanged={replace}
          onDeleted={() => {
            select(null);
            setReloads((n) => n + 1);
          }}
        />
      ) : null}
      <Card>
        <CardHeader
          title="Recent uses"
          description="Who used which credential, for what. Never what was sent or received."
        />
        <div className="settings-body">
          <Journal entries={journal} />
        </div>
      </Card>
      {creating && overview ? (
        <CreateCredential
          overview={overview}
          onClose={() => setCreating(false)}
          onCreated={(created) => {
            setCreating(false);
            replace(created);
            select(created.name);
          }}
        />
      ) : null}
    </div>
  );
}
