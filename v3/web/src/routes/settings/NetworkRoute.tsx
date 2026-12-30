/**
 * Settings › Network route (SPEC-709, issue 1242): how everything palaia
 * runs reaches the internet — this server's own connection, the owner's
 * proxy, or an exit node of the owner's Tailscale network — server-wide,
 * with an override per component (palaia itself, each AI tool, each
 * add-on), and per component whether the route works and which address it
 * leaves through.
 *
 * One form, one Save: the proxy password and the Tailscale auth key are
 * write-only and belong to their address (the proxy's address and user name,
 * the exit node). Changing an address asks for its new credential or for
 * "none"; the saved one is never sent to another address. What is typed, and
 * the choice to go on without, belongs to the address shown at that moment:
 * any change of the address clears both, and a card that isn't shown sends
 * nothing of what was typed in it. Save and Remove send the settings'
 * revision, so a form or a dialog older than somebody else's change is refused
 * and the page reloaded. Remove takes a saved credential away at once, with a
 * confirm. When the hub can't tell which address a credential from an earlier
 * version belongs to, the page asks for it again.
 * While anything uses the proxy or the exit node, the route's state is
 * asked for every 10 s as long as the page is visible. Every string the hub
 * sends is rendered as plain text.
 */
import { type FormEvent, type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import {
  AddressInput,
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmDialog,
  ErrorState,
  Field,
  IconButton,
  Input,
  LoadingState,
  PageHeader,
  StatusPill,
  type StatusTone,
  useToast,
} from "../../components";
import {
  api,
  ApiError,
  NETWORK_PROXY_PASSWORD_SECRET,
  NETWORK_TAILSCALE_AUTH_KEY_SECRET,
  type NetworkComponent,
  type NetworkComponentStatus,
  type NetworkOverride,
  type NetworkRoute as Route,
  type NetworkRouteState,
  type NetworkSettings,
  type NetworkStatus,
} from "../../lib/api/client";
import { docsUrl } from "../../lib/docs";
import { describeApiError, describeSaveError } from "../../lib/errors";
import { exactTime, timeAgo } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import { TrashIcon } from "../../shell/icons";
import "./networkRoute.css";
import { networkRouteMessages } from "./NetworkRoute.messages";

/** How often the route's state is asked for while a proxy or exit node is
 * in use (the add-on rows of Add-ons follow a route at the same pace). */
export const STATUS_POLL_MS = 10_000;

/** The open Remove dialog: which credential, and the settings it was opened on. */
interface Removal {
  what: "password" | "authKey";
  revision: string;
}

type Text = (typeof networkRouteMessages.byLocale)["en"];

const ROUTES: Route[] = ["direct", "proxy", "tailscale"];

/** What the form edits; the two secrets are new values to store (empty:
 * keep what is stored). */
interface Draft {
  route: Route;
  proxyUrl: string;
  proxyUsername: string;
  exitNode: string;
  overrides: Record<string, NetworkOverride>;
  proxyPassword: string;
  authKey: string;
  /** After an address change: go on without a credential. */
  noPassword: boolean;
  noAuthKey: boolean;
}

function draftOf(settings: NetworkSettings): Draft {
  return {
    route: settings.route,
    proxyUrl: settings.proxy_url ?? "",
    proxyUsername: settings.proxy_username ?? "",
    exitNode: settings.tailscale_exit_node ?? "",
    overrides: Object.fromEntries(settings.components.map((c) => [c.id, c.override])),
    proxyPassword: "",
    authKey: "",
    noPassword: false,
    noAuthKey: false,
  };
}

/** A change of an address, with what was entered for the address before it
 * cleared: the only way the form changes one. */
function proxyChange(patch: Partial<Pick<Draft, "proxyUrl" | "proxyUsername">>): Partial<Draft> {
  return { ...patch, proxyPassword: "", noPassword: false };
}

function exitNodeChange(exitNode: string): Partial<Draft> {
  return { exitNode, authKey: "", noAuthKey: false };
}

/** Whether two answers of the hub differ in nothing but the credentials. */
function sameRoute(a: NetworkSettings, b: NetworkSettings): boolean {
  const { overrides: ofA, ...restA } = draftOf(a);
  const { overrides: ofB, ...restB } = draftOf(b);
  return (
    JSON.stringify(restA) === JSON.stringify(restB) &&
    Object.keys({ ...ofA, ...ofB }).every((id) => (ofA[id] ?? "default") === (ofB[id] ?? "default"))
  );
}

/** Whether the draft moves a stored credential's address, so the owner has
 * to say what the new address gets. */
function asksPassword(draft: Draft, settings: NetworkSettings): boolean {
  return (
    settings.proxy_password_set &&
    (draft.proxyUrl.trim() !== (settings.proxy_url ?? "") ||
      draft.proxyUsername.trim() !== (settings.proxy_username ?? ""))
  );
}

function asksAuthKey(draft: Draft, settings: NetworkSettings): boolean {
  return (
    settings.tailscale_auth_key_set && draft.exitNode.trim() !== (settings.tailscale_exit_node ?? "")
  );
}

function effectiveOf(draft: Draft, id: string): Route {
  const override = draft.overrides[id] ?? "default";
  return override === "default" ? draft.route : override;
}

/** The routes the saved settings put to use. */
function routesInUse(settings: NetworkSettings): Set<Route> {
  const used = new Set<Route>(settings.components.map((c) => c.effective));
  if (settings.components.length === 0) used.add(settings.route);
  return used;
}

function optionText(route: Route, t: Text): string {
  return route === "direct" ? t.optionDirect : route === "proxy" ? t.optionProxy : t.optionTailscale;
}

function shortText(route: Route, t: Text): string {
  return route === "direct" ? t.shortDirect : route === "proxy" ? t.shortProxy : t.shortTailscale;
}

function capitalize(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

const ROUTE_STATE_TONE: Record<NetworkRouteState["state"], StatusTone> = {
  reachable: "ok",
  starting: "info",
  unreachable: "error",
};

function routeStateWord(state: NetworkRouteState | null, t: Text): string {
  if (!state) return t.stateNotChecked;
  return state.state === "reachable"
    ? t.stateReachable
    : state.state === "starting"
      ? t.stateStarting
      : t.stateUnreachable;
}

const COMPONENT_TONE: Record<NetworkComponentStatus["state"], StatusTone> = {
  ok: "ok",
  failing: "error",
  unverified: "neutral",
  ignores: "warn",
  not_enforced: "warn",
  no_traffic: "info",
};

function componentStateWord(state: NetworkComponentStatus["state"], t: Text): string {
  switch (state) {
    case "ok":
      return t.stateOk;
    case "failing":
      return t.stateFailing;
    case "ignores":
      return t.stateIgnores;
    case "not_enforced":
      return t.stateNotEnforced;
    case "no_traffic":
      return t.stateNoTraffic;
    default:
      return t.stateUnverified;
  }
}

/** "2 min ago" with the exact moment as its tooltip. */
function Ago({ iso, render }: { iso: string; render: (ago: string) => string }) {
  const locale = useLocale();
  return <span title={exactTime(iso, locale)}>{render(timeAgo(iso, undefined, locale))}</span>;
}

/** `/api/network` and the form's draft of it: `undefined` while loading,
 * `null` when it failed. The draft starts from what is saved; after that
 * only a save resets it, so removing a secret keeps what is being edited. */
function useNetwork() {
  const [settings, setSettings] = useState<NetworkSettings | null | undefined>(undefined);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const take = useCallback((loaded: NetworkSettings) => {
    setSettings(loaded);
    setDraft(draftOf(loaded));
  }, []);
  const load = useCallback(async () => {
    setLoadError(null);
    setSettings(undefined);
    try {
      take(await api.network());
    } catch (err) {
      setLoadError(err);
      setSettings(null);
    }
  }, [take]);
  useEffect(() => {
    let cancelled = false;
    api
      .network()
      .then((first) => {
        if (!cancelled) take(first);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setLoadError(err);
        setSettings(null);
      });
    return () => {
      cancelled = true;
    };
  }, [take]);
  return { settings, setSettings, draft, setDraft, take, loadError, load };
}

/** The route's state: read once, again after every save, and every
 * `STATUS_POLL_MS` while `follow` holds and the page is visible. */
function useNetworkStatus(follow: boolean) {
  const [status, setStatus] = useState<NetworkStatus | null | undefined>(undefined);
  const refresh = useCallback(async () => {
    try {
      setStatus(await api.networkStatus());
    } catch {
      // Keep the last answer; a status that never came is "couldn't read".
      setStatus((prev) => (prev === undefined ? null : prev));
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .networkStatus()
      .then((first) => {
        if (!cancelled) setStatus(first);
      })
      .catch(() => {
        if (!cancelled) setStatus((prev) => (prev === undefined ? null : prev));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!follow) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let running = false;
    let stopped = false;
    const hidden = () => document.visibilityState === "hidden";
    const schedule = () => {
      if (!stopped && !hidden() && timer === null) timer = setTimeout(tick, STATUS_POLL_MS);
    };
    const tick = async () => {
      timer = null;
      if (stopped || hidden() || running) return;
      running = true;
      await refresh();
      running = false;
      schedule();
    };
    const onVisibility = () => {
      if (hidden()) {
        if (timer !== null) clearTimeout(timer);
        timer = null;
      } else if (timer === null && !running) {
        void tick();
      }
    };
    schedule();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      if (timer !== null) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [follow, refresh]);

  return { status, setStatus, refresh };
}

export function NetworkRoute() {
  const t = useMessages(networkRouteMessages);
  const locale = useLocale();
  const { settings, setSettings, draft, setDraft, take, loadError, load } = useNetwork();
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ title: string; text: string } | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Removal | null>(null);
  const [removeBusy, setRemoveBusy] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const toast = useToast();

  const used = useMemo(() => (settings ? routesInUse(settings) : new Set<Route>()), [settings]);
  const follow = used.has("proxy") || used.has("tailscale");
  const { status, setStatus, refresh } = useNetworkStatus(follow);

  const header = (
    <PageHeader back={{ to: "/settings", label: t.settings }} title={t.title} description={t.description} />
  );

  if (settings === undefined || (settings && !draft)) {
    return (
      <div className="stack narrow">
        {header}
        <LoadingState label={t.loading} />
      </div>
    );
  }
  if (settings === null || !draft) {
    return (
      <div className="stack narrow">
        {header}
        <ErrorState title={t.loadFailed} onRetry={() => void load()}>
          <p>{describeApiError(loadError, locale)}</p>
        </ErrorState>
      </div>
    );
  }

  const set = (patch: Partial<Draft>) => setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
  const draftUses = (route: Route) =>
    draft.route === route || settings.components.some((c) => effectiveOf(draft, c.id) === route);
  const askPassword = asksPassword(draft, settings);
  const askAuthKey = asksAuthKey(draft, settings);
  const proxyShown = draftUses("proxy") || askPassword || settings.proxy_password_asked;
  const tailscaleShown = draftUses("tailscale") || askAuthKey || settings.tailscale_auth_key_asked;
  const offerNoPassword = askPassword || settings.proxy_password_asked;
  const offerNoAuthKey = askAuthKey || settings.tailscale_auth_key_asked;

  async function save(event?: FormEvent) {
    event?.preventDefault();
    if (!draft || !settings || saving) return;
    const undecided =
      askPassword && !draft.proxyPassword && !draft.noPassword
        ? t.decidePassword
        : askAuthKey && !draft.authKey && !draft.noAuthKey
          ? t.decideAuthKey
          : null;
    if (undecided) {
      setSaveError({ title: t.saveFailed, text: undecided });
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      const overrides: Record<string, Route> = {};
      for (const [id, override] of Object.entries(draft.overrides)) {
        if (override !== "default") overrides[id] = override;
      }
      // A new credential travels with the address it belongs to: the hub
      // stores it only once it accepts the whole change, so a refused proxy
      // address never leaves its password with the proxy set before. A card
      // that isn't shown sends what is saved, and no credential.
      const proxy = proxyShown ? draft : draftOf(settings);
      const tailscale = tailscaleShown ? draft : draftOf(settings);
      const saved = await api.putNetwork({
        revision: settings.revision,
        route: draft.route,
        proxy_url: proxy.proxyUrl.trim() || null,
        proxy_username: proxy.proxyUsername.trim() || null,
        tailscale_exit_node: tailscale.exitNode.trim() || null,
        overrides,
        ...(proxy.proxyPassword ? { proxy_password: proxy.proxyPassword } : {}),
        ...(tailscale.authKey ? { tailscale_auth_key: tailscale.authKey } : {}),
        no_proxy_password: offerNoPassword && proxy.noPassword && !proxy.proxyPassword,
        no_tailscale_auth_key: offerNoAuthKey && tailscale.noAuthKey && !tailscale.authKey,
      });
      take(saved);
      toast.show(t.saved);
      void refresh();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Changed elsewhere since this form was loaded: start from what holds now.
        await load();
        setSaveError({ title: t.staleTitle, text: t.staleText });
      } else {
        setSaveError({ title: t.saveFailed, text: describeSaveError(err, locale) });
      }
    } finally {
      setSaving(false);
    }
  }

  async function check() {
    setChecking(true);
    setCheckError(null);
    try {
      setStatus(await api.checkNetwork());
    } catch (err) {
      setCheckError(describeApiError(err, locale));
    } finally {
      setChecking(false);
    }
  }

  async function removeSecret() {
    if (!removing) return;
    setRemoveBusy(true);
    setRemoveError(null);
    try {
      await api
        .deleteSecret(
          removing.what === "password" ? NETWORK_PROXY_PASSWORD_SECRET : NETWORK_TAILSCALE_AUTH_KEY_SECRET,
          removing.revision,
        )
        .catch((err: unknown) => {
          // Already gone is what was asked for.
          if (!(err instanceof ApiError && err.status === 404)) throw err;
        });
      const fresh = await api.network();
      // What is being edited stays. The form goes on from the revision the
      // removal made, unless somebody changed the route since: then it keeps
      // the one it started from, and Save says so.
      setSettings((prev) =>
        prev
          ? {
              ...prev,
              proxy_password_set: fresh.proxy_password_set,
              tailscale_auth_key_set: fresh.tailscale_auth_key_set,
              proxy_password_asked: fresh.proxy_password_asked,
              tailscale_auth_key_asked: fresh.tailscale_auth_key_asked,
              revision: sameRoute(prev, fresh) ? fresh.revision : prev.revision,
            }
          : fresh,
      );
      setRemoving(null);
      void refresh();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // The credential the dialog was opened for is not the current one.
        setRemoving(null);
        await load();
        setSaveError({ title: t.staleTitle, text: t.staleText });
      } else {
        setRemoveError(describeApiError(err, locale));
      }
    } finally {
      setRemoveBusy(false);
    }
  }

  return (
    <div className="stack narrow">
      {header}

      <StatusCard
        settings={settings}
        status={status}
        used={used}
        checking={checking}
        checkError={checkError}
        onCheck={() => void check()}
        t={t}
      />

      <form className="stack" onSubmit={(event) => void save(event)} noValidate>
        <Card>
          <CardHeader title={t.serverWideTitle} description={t.serverWideDescription} />
          <div className="settings-body">
            <p className="t-sm t-muted">{t.whyText}</p>
            <div className="radiocards" role="radiogroup" aria-label={t.serverWideTitle}>
              {ROUTES.map((route) => {
                const on = draft.route === route;
                const name =
                  route === "direct"
                    ? t.routeDirectName
                    : route === "proxy"
                      ? t.routeProxyName
                      : t.routeTailscaleName;
                const text =
                  route === "direct"
                    ? t.routeDirectText
                    : route === "proxy"
                      ? t.routeProxyText
                      : t.routeTailscaleText;
                return (
                  <button
                    type="button"
                    role="radio"
                    key={route}
                    aria-checked={on}
                    className={["radiocard", on ? "radiocard--on" : ""].filter(Boolean).join(" ")}
                    onClick={() => set({ route })}
                  >
                    <span className="radiocard__pick" />
                    <span className="grow">
                      <span className="radiocard__name">{name}</span>
                      <span className="radiocard__when">{text}</span>
                    </span>
                  </button>
                );
              })}
            </div>
            <p className="t-sm">
              <a href={docsUrl("/network-route/", locale)} target="_blank" rel="noreferrer">
                {t.docsLink}
              </a>
            </p>
          </div>
        </Card>

        {proxyShown ? (
          <Card>
            <CardHeader title={t.proxyTitle} description={t.proxyDescription} />
            <div className="settings-body">
              <AddressInput
                label={t.proxyUrlLabel}
                hint={t.proxyUrlHint}
                value={draft.proxyUrl}
                onValue={(proxyUrl) => set(proxyChange({ proxyUrl }))}
                placeholder="socks5://proxy.example.net:1080"
                problem={(value) =>
                  /^(http|socks5h?):\/\/[^\s/@?#]+:[1-9]\d{0,4}\/?$/i.test(value) ? undefined : t.proxyUrlHint
                }
              />
              <Field label={t.proxyUsernameLabel} optional>
                <Input
                  value={draft.proxyUsername}
                  onChange={(event) => set(proxyChange({ proxyUsername: event.target.value }))}
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
              {settings.proxy_password_asked ? (
                <Callout tone="warn" title={t.askedPasswordTitle}>
                  <p>{t.askedPasswordText}</p>
                </Callout>
              ) : null}
              <SecretField
                label={t.proxyPasswordLabel}
                stored={settings.proxy_password_set}
                optional={!askPassword}
                hint={
                  askPassword
                    ? t.decidePassword
                    : settings.proxy_password_set
                      ? t.proxyPasswordHintSet
                      : t.proxyPasswordHintUnset
                }
                value={draft.proxyPassword}
                onChange={(value) => set({ proxyPassword: value, noPassword: false })}
                without={
                  offerNoPassword
                    ? { label: askPassword ? t.noPassword : t.withoutPassword, checked: draft.noPassword }
                    : null
                }
                onWithout={(checked) => set({ noPassword: checked, ...(checked ? { proxyPassword: "" } : {}) })}
                removeLabel={t.removePassword}
                onRemove={() => {
                  setRemoveError(null);
                  setRemoving({ what: "password", revision: settings.revision });
                }}
                t={t}
              />
            </div>
          </Card>
        ) : null}

        {tailscaleShown ? (
          <Card>
            <CardHeader title={t.tailscaleTitle} description={t.tailscaleDescription} />
            <div className="settings-body">
              <Field label={t.exitNodeLabel} hint={t.exitNodeHint}>
                <Input
                  value={draft.exitNode}
                  onChange={(event) => set(exitNodeChange(event.target.value))}
                  placeholder="100.101.102.103"
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
              {settings.tailscale_auth_key_asked ? (
                <Callout tone="warn" title={t.askedAuthKeyTitle}>
                  <p>{t.askedAuthKeyText}</p>
                </Callout>
              ) : null}
              <SecretField
                label={t.authKeyLabel}
                stored={settings.tailscale_auth_key_set}
                optional={settings.tailscale_auth_key_set && !askAuthKey}
                hint={
                  askAuthKey
                    ? t.decideAuthKey
                    : settings.tailscale_auth_key_set
                      ? t.authKeyHintSet
                      : t.authKeyHintUnset
                }
                value={draft.authKey}
                onChange={(value) => set({ authKey: value, noAuthKey: false })}
                without={
                  offerNoAuthKey
                    ? { label: askAuthKey ? t.noAuthKey : t.withoutAuthKey, checked: draft.noAuthKey }
                    : null
                }
                onWithout={(checked) => set({ noAuthKey: checked, ...(checked ? { authKey: "" } : {}) })}
                removeLabel={t.removeAuthKey}
                onRemove={() => {
                  setRemoveError(null);
                  setRemoving({ what: "authKey", revision: settings.revision });
                }}
                t={t}
              />
            </div>
          </Card>
        ) : null}

        <ComponentsCard
          components={settings.components}
          draft={draft}
          status={status}
          onOverride={(id, override) =>
            set({ overrides: { ...draft.overrides, [id]: override } })
          }
          t={t}
        />

        {saveError ? (
          <Callout tone="error" role="alert" title={saveError.title}>
            <p>{saveError.text}</p>
          </Callout>
        ) : null}
        <div className="row row--wrap">
          <Button type="submit" variant="primary" loading={saving}>
            {saving ? t.saving : t.save}
          </Button>
        </div>
      </form>

      <ConfirmDialog
        open={removing !== null}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void removeSecret()}
        title={removing?.what === "password" ? t.removePasswordTitle : t.removeAuthKeyTitle}
        confirmLabel={t.remove}
        destructive
        busy={removeBusy}
      >
        <p>{removing?.what === "password" ? t.removePasswordText : t.removeAuthKeyText}</p>
        {removeError ? (
          <Callout tone="error" role="alert" title={t.removeFailed}>
            <p>{removeError}</p>
          </Callout>
        ) : null}
      </ConfirmDialog>
    </div>
  );
}

/** A write-only secret: whether one is stored, a field for a new value,
 * and Remove while one is stored. `without`: the address changed, or palaia
 * asks for the credential again, so the owner may also choose to go on
 * without one. The stored value never
 * reaches the page. */
function SecretField({
  label,
  stored,
  optional,
  hint,
  value,
  onChange,
  without,
  onWithout,
  removeLabel,
  onRemove,
  t,
}: {
  label: string;
  stored: boolean;
  optional: boolean;
  hint: string;
  value: string;
  onChange: (value: string) => void;
  without: { label: string; checked: boolean } | null;
  onWithout: (checked: boolean) => void;
  removeLabel: string;
  onRemove: () => void;
  t: Text;
}) {
  return (
    <div className="stack stack--2">
      <Field label={label} hint={hint} optional={optional}>
        <Input
          type="password"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          autoComplete="new-password"
          spellCheck={false}
        />
      </Field>
      {without ? (
        <label className="checkrow">
          <input
            type="checkbox"
            checked={without.checked}
            onChange={(event) => onWithout(event.target.checked)}
          />
          <span>{without.label}</span>
        </label>
      ) : null}
      <div className="row row--wrap">
        {stored ? (
          <>
            <StatusPill tone="ok">{t.secretSaved}</StatusPill>
            <IconButton title={removeLabel} className="iconbtn--danger" onClick={onRemove}>
              <TrashIcon className="icon" />
            </IconButton>
          </>
        ) : (
          <span className="t-sm t-muted">{t.secretNotSet}</span>
        )}
      </div>
    </div>
  );
}

function StatusCard({
  settings,
  status,
  used,
  checking,
  checkError,
  onCheck,
  t,
}: {
  settings: NetworkSettings;
  status: NetworkStatus | null | undefined;
  used: Set<Route>;
  checking: boolean;
  checkError: string | null;
  onCheck: () => void;
  t: Text;
}) {
  const allDirect = !used.has("proxy") && !used.has("tailscale");
  const lines: { key: string; tone: StatusTone | null; word: string | null; title: string; detail: ReactNode }[] = [];

  const routeLine = (key: "proxy" | "tailscale", title: string) => {
    const state = status?.routes[key] ?? null;
    const parts: ReactNode[] = [];
    if (state?.state === "unreachable" && state.detail) parts.push(state.detail);
    else if (state?.address) parts.push(t.leavesThrough(state.address));
    else if (state?.detail) parts.push(state.detail);
    if (state?.state === "unreachable" && state.last_ok_at) {
      parts.push(<Ago key="ok" iso={state.last_ok_at} render={t.lastWorked} />);
    }
    if (state?.checked_at) parts.push(<Ago key="checked" iso={state.checked_at} render={t.checkedAgo} />);
    lines.push({
      key,
      tone: state ? ROUTE_STATE_TONE[state.state] : "neutral",
      word: routeStateWord(state, t),
      title,
      detail: joinParts(parts),
    });
  };

  if (used.has("proxy")) {
    routeLine("proxy", settings.proxy_url ? t.proxyTarget(settings.proxy_url) : t.routeProxyName);
  }
  if (used.has("tailscale")) {
    routeLine(
      "tailscale",
      settings.tailscale_exit_node ? t.exitNodeTarget(settings.tailscale_exit_node) : t.routeTailscaleName,
    );
  }
  if (used.has("direct")) {
    const direct = status?.routes.direct;
    const parts: ReactNode[] = [];
    if (direct?.address) parts.push(t.leavesThrough(direct.address));
    const checkedAt = direct?.checked_at ?? null;
    if (checkedAt) parts.push(<Ago key="checked" iso={checkedAt} render={t.checkedAgo} />);
    lines.push({ key: "direct", tone: null, word: null, title: t.routeDirectName, detail: joinParts(parts) });
  }

  // Read out when a route's state changes, not on every poll.
  const spoken = lines
    .filter((line) => line.word)
    .map((line) => `${line.title}: ${line.word}`)
    .join(". ");
  const gateway = status?.gateway;

  return (
    <Card>
      <CardHeader
        title={t.statusTitle}
        description={allDirect ? t.allDirect : undefined}
        actions={
          <Button size="sm" onClick={onCheck} loading={checking}>
            {checking ? t.checking : t.checkNow}
          </Button>
        }
      />
      <div className="settings-body">
        <p className="sr-only" role="status" aria-live="polite">
          {spoken}
        </p>
        {gateway?.state === "unavailable" ? (
          <Callout tone="error" title={t.gatewayUnavailable}>
            <p>{gateway.detail ?? t.gatewayUnavailableText}</p>
          </Callout>
        ) : gateway?.state === "starting" ? (
          <Callout tone="info" title={t.gatewayStarting}>
            <p>{t.gatewayStartingText}</p>
          </Callout>
        ) : null}
        {checkError ? (
          <Callout tone="error" role="alert" title={t.checkFailed}>
            <p>{checkError}</p>
          </Callout>
        ) : null}
        {status === null ? <p className="t-sm t-muted">{t.statusUnavailable}</p> : null}
        <ul className="check-list" data-testid="route-summary">
          {lines.map((line) => (
            <li className="check-list__item" key={line.key}>
              {line.tone && line.word ? <StatusPill tone={line.tone}>{line.word}</StatusPill> : null}
              <span className="check-list__text">
                <span className="check-list__title netroute-break">{line.title}</span>
                {line.detail ? <span className="check-list__detail">{line.detail}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

function joinParts(parts: ReactNode[]): ReactNode {
  if (parts.length === 0) return null;
  return parts.flatMap((part, index) => (index === 0 ? [part] : [" · ", part]));
}

function ComponentsCard({
  components,
  draft,
  status,
  onOverride,
  t,
}: {
  components: NetworkComponent[];
  draft: Draft;
  status: NetworkStatus | null | undefined;
  onOverride: (id: string, override: NetworkOverride) => void;
  t: Text;
}) {
  const byId = new Map((status?.components ?? []).map((entry) => [entry.id, entry]));
  // An AI tool that isn't installed is listed only while it keeps a route
  // of its own, so a saved choice never disappears unseen.
  const visible = (c: NetworkComponent) =>
    c.kind !== "aitool" || c.installed || (draft.overrides[c.id] ?? "default") !== "default";
  const groups: { id: string; title: string; rows: NetworkComponent[] }[] = [
    { id: "hub", title: t.groupPalaia, rows: components.filter((c) => c.kind === "hub") },
    { id: "aitool", title: t.groupAiTools, rows: components.filter((c) => c.kind === "aitool" && visible(c)) },
    { id: "addon", title: t.groupAddons, rows: components.filter((c) => c.kind === "addon") },
  ].filter((group) => group.rows.length > 0);
  const hiddenTools = components.some((c) => c.kind === "aitool" && !visible(c));

  return (
    <Card>
      <CardHeader title={t.componentsTitle} description={t.componentsDescription} />
      <div className="table-wrap">
        <table className="table table--flush netroute-table">
          <caption className="sr-only">{t.componentsCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{t.colComponent}</th>
              <th scope="col">{t.colRoute}</th>
              <th scope="col">{t.colState}</th>
              <th scope="col" className="table__secondary">
                {t.colChecked}
              </th>
            </tr>
          </thead>
          {groups.map((group) => (
            <tbody key={group.id}>
              <tr className="table__group">
                <th colSpan={4} scope="rowgroup">
                  {group.title} · {group.rows.length}
                </th>
              </tr>
              {group.rows.map((component) => (
                <ComponentRow
                  key={component.id}
                  component={component}
                  draft={draft}
                  entry={byId.get(component.id)}
                  onOverride={onOverride}
                  t={t}
                />
              ))}
            </tbody>
          ))}
        </table>
      </div>
      {hiddenTools ? (
        <div className="settings-body">
          <p className="t-sm t-muted">{t.hiddenToolsNote}</p>
        </div>
      ) : null}
    </Card>
  );
}

function ComponentRow({
  component,
  draft,
  entry,
  onOverride,
  t,
}: {
  component: NetworkComponent;
  draft: Draft;
  entry: NetworkComponentStatus | undefined;
  onOverride: (id: string, override: NetworkOverride) => void;
  t: Text;
}) {
  const override = draft.overrides[component.id] ?? "default";
  const effective = effectiveOf(draft, component.id);
  const pending = effective !== component.effective;
  const description =
    component.kind === "hub"
      ? t.hubDescription
      : component.kind === "aitool"
        ? component.installed
          ? t.aiToolDescription
          : t.notInstalled
        : null;

  let state: ReactNode;
  if (pending) {
    state = <span className="t-sm t-muted">{t.pendingSave}</span>;
  } else {
    const kind = entry && entry.effective === component.effective ? entry.state : "unverified";
    const lines: ReactNode[] = [];
    if (entry && kind !== "unverified") {
      if (entry.address) lines.push(t.leavesThrough(entry.address));
      if (entry.detail) lines.push(entry.detail);
      else if (kind === "ignores") lines.push(t.ignoresHint);
      else if (kind === "not_enforced") lines.push(t.notEnforcedHint);
      if (entry.last_used_at) {
        lines.push(<Ago key="used" iso={entry.last_used_at} render={t.lastTraffic} />);
      }
    }
    state = (
      <span className="netroute-state">
        <StatusPill tone={COMPONENT_TONE[kind]}>{componentStateWord(kind, t)}</StatusPill>
        {lines.map((line, index) => (
          <span key={index} className="t-sm t-muted netroute-break">
            {line}
          </span>
        ))}
      </span>
    );
  }

  return (
    <tr>
      <th scope="row">
        <span className="table__name">
          <span className="netroute-break">{component.name}</span>
          {description ? <span className="t-meta">{description}</span> : null}
        </span>
      </th>
      <td>
        <span className="netroute-route">
          <select
            className="input netroute-select"
            aria-label={t.overrideLabel(component.name)}
            value={override}
            onChange={(event) => onOverride(component.id, event.target.value as NetworkOverride)}
          >
            <option value="default">{t.overrideDefault(shortText(draft.route, t))}</option>
            {ROUTES.map((route) => (
              <option key={route} value={route}>
                {optionText(route, t)}
              </option>
            ))}
          </select>
          <span className="t-meta">{t.inEffect(shortText(effective, t))}</span>
        </span>
      </td>
      <td>{state}</td>
      <td className="table__secondary t-meta">
        {entry?.checked_at && !pending ? (
          <Ago iso={entry.checked_at} render={capitalize} />
        ) : (
          "–"
        )}
      </td>
    </tr>
  );
}
