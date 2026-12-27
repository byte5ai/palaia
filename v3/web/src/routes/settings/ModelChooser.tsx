/**
 * The model choice (SPEC-701 "Choosing"), shared by Settings › Model and
 * the first-run setup: the AI tools on the palaia server first, each with
 * its plan and state; then "Use an API key instead", billed per use with a
 * monthly limit; then "No model – don't tidy up".
 *
 * An API key goes to the hub's write-only secret store under the
 * provider's own name, never into the model setting itself.
 */
import { type ReactNode, useState } from "react";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Field, Input } from "../../components/Field";
import { StatusPill } from "../../components/StatusPill";
import type {
  AiToolName,
  AiToolRow,
  ModelProvider,
  ModelUpdate,
  ModelView,
} from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { errorMessages } from "../../lib/errors.messages";
import { type Locale, messagesFor, useLocale, useMessages } from "../../lib/i18n";
import { modelMessages } from "./Model.messages";
import type { AiToolsState } from "./useAiTools";
import "./aiTools.css";

/** The hub's default monthly limit for a new API choice
 * (`model_settings.DEFAULT_MONTHLY_LIMIT_USD`). */
const DEFAULT_MONTHLY_LIMIT_USD = 10;

type Pick = { kind: "tool"; tool: AiToolName } | { kind: "api" } | { kind: "none" };

/** The hub's reason for a refusal, as it wrote it; anything else in plain words. */
function reasonOf(err: unknown, locale: Locale): string {
  if (err instanceof ApiError) {
    const detail = (err.body as { detail?: unknown } | undefined)?.detail;
    if (detail !== undefined && typeof detail !== "string") {
      return messagesFor(errorMessages, locale).unexpected(err.status);
    }
  }
  return describeApiError(err, locale);
}

/** A number typed in either language ("2.5" or "2,5"); `null` when empty,
 * `NaN` when it is not a number of 0 or more. */
function parseAmount(text: string): number | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const value = Number(trimmed.replace(",", "."));
  return Number.isFinite(value) && value >= 0 ? value : Number.NaN;
}

function amountText(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function initialPick(model: ModelView, requireAnswer: boolean): Pick | null {
  if (model.choice === "tool" && model.tool) return { kind: "tool", tool: model.tool };
  if (model.choice === "api") return { kind: "api" };
  return requireAnswer ? null : { kind: "none" };
}

export function ModelChooser({
  model,
  tools,
  onSaved,
  saveLabel,
  requireAnswer = false,
  toolsAction,
  toolsPanel,
}: {
  model: ModelView;
  tools: AiToolsState;
  onSaved: (model: ModelView) => void | Promise<void>;
  saveLabel?: ReactNode;
  /** Setup: nothing is chosen until the person chooses ("No model" is a
   * choice, too). Settings start at the current choice. */
  requireAnswer?: boolean;
  /** Where to install or sign in to a tool from here. */
  toolsAction?: ReactNode;
  /** The AI tools themselves, shown under the action (setup). */
  toolsPanel?: ReactNode;
}) {
  const t = useMessages(modelMessages);
  const locale = useLocale();
  const [pick, setPick] = useState<Pick | null>(() => initialPick(model, requireAnswer));
  const startProvider =
    model.providers.find((p) => p.id === model.api?.provider) ?? model.providers[0];
  const [providerId, setProviderId] = useState(startProvider?.id ?? "anthropic");
  const [modelName, setModelName] = useState(
    model.api?.provider === startProvider?.id && model.api?.model
      ? model.api.model
      : (startProvider?.default_model ?? ""),
  );
  const [baseUrl, setBaseUrl] = useState(model.api?.base_url ?? "");
  const [key, setKey] = useState("");
  const [limit, setLimit] = useState(amountText(model.api?.monthly_limit_usd ?? DEFAULT_MONTHLY_LIMIT_USD));
  const [priceIn, setPriceIn] = useState(amountText(model.api?.price_input_per_mtok));
  const [priceOut, setPriceOut] = useState(amountText(model.api?.price_output_per_mtok));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [missed, setMissed] = useState(false);

  const provider: ModelProvider | undefined = model.providers.find((p) => p.id === providerId);
  const keyStored = Boolean(model.api?.has_key && model.api.provider === providerId);
  const money = new Intl.NumberFormat(locale, { style: "currency", currency: "USD" });

  function chooseProvider(id: string) {
    const next = model.providers.find((p) => p.id === id);
    if (!next) return;
    setProviderId(next.id);
    // The saved model and prices belong to the saved provider only.
    const saved = model.api?.provider === next.id ? model.api : null;
    setModelName(saved?.model || next.default_model);
    setBaseUrl(saved?.base_url ?? "");
    setPriceIn(amountText(saved?.price_input_per_mtok));
    setPriceOut(amountText(saved?.price_output_per_mtok));
    setKey("");
  }

  const limitValue = parseAmount(limit);
  const priceInValue = parseAmount(priceIn);
  const priceOutValue = parseAmount(priceOut);
  const limitError = limitValue === null || Number.isNaN(limitValue) ? t.numberError : undefined;
  const priceInError = Number.isNaN(priceInValue) ? t.numberError : undefined;
  const priceOutError = Number.isNaN(priceOutValue) ? t.numberError : undefined;
  const baseUrlError =
    provider?.needs_base_url && !/^https?:\/\/\S+$/.test(baseUrl.trim()) ? t.baseUrlError : undefined;
  const apiInvalid = Boolean(limitError || priceInError || priceOutError || baseUrlError || !provider);
  const canSave = pick !== null && !(pick.kind === "api" && apiInvalid);

  async function save() {
    if (!pick || !canSave) return;
    setBusy(true);
    setProblem(null);
    try {
      let body: ModelUpdate;
      if (pick.kind === "tool") {
        body = { choice: "tool", tool: pick.tool };
      } else if (pick.kind === "none") {
        body = { choice: "none" };
      } else {
        const chosen = provider!;
        // The key first: the hub accepts the API choice only once it has one.
        if (key.trim()) await api.storeSecret(chosen.key_secret, key.trim());
        body = {
          choice: "api",
          api: {
            provider: chosen.id,
            model: modelName.trim() || chosen.default_model,
            base_url: chosen.needs_base_url ? baseUrl.trim() : null,
            monthly_limit_usd: limitValue ?? 0,
            price_input_per_mtok: priceInValue,
            price_output_per_mtok: priceOutValue,
          },
        };
      }
      const saved = await api.updateModel(body);
      setKey("");
      await onSaved(saved);
    } catch (err) {
      setProblem(reasonOf(err, locale));
    } finally {
      setBusy(false);
    }
  }

  const rows = tools.view?.available ? tools.view.tools : [];
  const usable = rows.filter((row) => row.state === "signed_in");
  // The tools list above shows every tool with its state; here only what
  // can be chosen, plus a saved tool that is no longer ready (issue #1240).
  const others = rows.filter(
    (row) => row.state !== "signed_in" && model.choice === "tool" && model.tool === row.tool,
  );

  function toolLine(row: AiToolRow): string | null {
    switch (row.state) {
      case "signed_in":
        return row.plan ? t.toolPlan(row.plan) : null;
      case "not_installed":
        return t.toolNotInstalled;
      case "signed_out":
        return t.toolSignedOut;
      case "sign_in_unknown":
        return t.toolSignInUnknown;
      case "checking":
        return t.toolChecking;
      case "check_incomplete":
        return t.toolCheckIncomplete;
      case "cannot_confine":
        return row.confinement_reason
          ? t.toolCannotConfine(row.confinement_reason)
          : t.toolCannotConfineNoReason;
    }
  }

  // Detection takes seconds, and so does the check of a tool it finds
  // first: until both are through, the list of choices says so where the
  // tool will appear, never "no tool" (which reads as the final answer).
  const beingChecked = rows.filter((row) => row.state === "checking" && !others.includes(row));
  const searching =
    tools.view === undefined ||
    (tools.checking && usable.length + others.length + beingChecked.length === 0);

  const isPicked = (candidate: Pick) =>
    pick !== null &&
    pick.kind === candidate.kind &&
    (candidate.kind !== "tool" || (pick.kind === "tool" && pick.tool === candidate.tool));

  const card = (
    candidate: Pick,
    name: ReactNode,
    when: ReactNode,
    extra?: ReactNode,
  ) => {
    const on = isPicked(candidate);
    return (
      <button
        key={candidate.kind === "tool" ? candidate.tool : candidate.kind}
        type="button"
        role="radio"
        aria-checked={on}
        className={["radiocard", on ? "radiocard--on" : ""].filter(Boolean).join(" ")}
        onClick={() => {
          setPick(candidate);
          setProblem(null);
          setMissed(false);
        }}
      >
        <span className="radiocard__pick" />
        <span className="grow">
          <span className="row row--wrap">
            <span className="radiocard__name">{name}</span>
            {extra}
          </span>
          {when ? <span className="radiocard__when">{when}</span> : null}
        </span>
      </button>
    );
  };

  /** Holds the place of a choice that is still being looked for or checked. */
  const waitingCard = (key: string, name: ReactNode, when: ReactNode) => (
    <div key={key} className="radiocard radiocard--wait" role="status">
      <span className="radiocard__spinner" aria-hidden="true" />
      <span className="grow">
        <span className="radiocard__name">{name}</span>
        <span className="radiocard__when">{when}</span>
      </span>
    </div>
  );

  // `null`: the hub cannot read its spending record; API-key runs stop
  // until it can, and every other choice stays open.
  const usage = model.usage;
  const showUsage =
    usage !== null && (model.choice === "api" || usage.runs > 0 || usage.limit_reached);

  return (
    <div className="stack stack--5">
      {model.runner_override ? (
        <Callout tone="warn" title={t.overrideTitle}>
          <p>{t.overrideText}</p>
        </Callout>
      ) : null}

      <div className="stack stack--2">
        <h2 className="model-section-title">{t.toolsTitle}</h2>
        <p className="t-sm t-muted">{t.toolsText}</p>
        {tools.view === undefined ? null : tools.view === null ? (
          <p className="t-sm t-muted">{t.toolsFailed}</p>
        ) : !tools.view.available ? (
          <p className="t-sm t-muted">{t.toolsUnavailable}</p>
        ) : usable.length === 0 && beingChecked.length === 0 && !searching ? (
          <p className="t-sm t-muted">{t.toolsNone}</p>
        ) : null}
        {tools.view?.available ? (
          <div className="row row--wrap">
            <Button size="sm" loading={tools.checking} onClick={() => void tools.checkAgain()}>
              {tools.checking ? t.checking : t.checkAgain}
            </Button>
            {toolsAction}
          </div>
        ) : null}
        {toolsPanel}
      </div>

      <div className="model-choices radiocards" role="radiogroup" aria-label={t.title}>
        {usable.map((row) => card({ kind: "tool", tool: row.tool }, row.label, toolLine(row)))}
        {/* A saved tool that is no longer ready stays visible as chosen. */}
        {others.map((row) =>
          card(
            { kind: "tool", tool: row.tool },
            row.label,
            toolLine(row),
            row.state === "checking" ? (
              <StatusPill tone="info" busy>
                {t.checking}
              </StatusPill>
            ) : undefined,
          ),
        )}
        {beingChecked.map((row) => waitingCard(row.tool, row.label, toolLine(row)))}
        {searching ? waitingCard("searching", t.toolsLoading, t.toolsLoadingTakes) : null}
        {card(
          { kind: "api" },
          t.apiTitle,
          t.apiText,
          <StatusPill tone="info">{t.billedPerUse}</StatusPill>,
        )}
        {card({ kind: "none" }, t.noneTitle, t.noneText)}
      </div>

      {pick?.kind === "api" ? (
        <section className="model-api" aria-label={t.apiTitle}>
          <Field label={t.providerLabel}>
            <select
              className="input"
              value={providerId}
              onChange={(event) => chooseProvider(event.target.value)}
            >
              {model.providers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </Field>
          {provider?.needs_base_url ? (
            <Field label={t.baseUrlLabel} hint={t.baseUrlHint} error={baseUrl ? baseUrlError : undefined}>
              <Input
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                placeholder="http://localhost:11434/v1"
                autoComplete="off"
                spellCheck={false}
              />
            </Field>
          ) : null}
          <Field
            label={t.modelLabel}
            hint={provider?.default_model ? t.modelHint(provider.default_model) : t.modelHintNoDefault}
          >
            <Input
              value={modelName}
              onChange={(event) => setModelName(event.target.value)}
              autoComplete="off"
              spellCheck={false}
            />
          </Field>
          <Field label={t.keyLabel} hint={keyStored ? t.keyHintStored : t.keyHintNew}>
            <Input
              type="password"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              autoComplete="off"
              spellCheck={false}
            />
          </Field>
          <Field label={t.limitLabel} hint={t.limitHint} error={limitError}>
            <Input
              inputMode="decimal"
              className="input--short"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
            />
          </Field>
          <p className="t-sm t-muted">
            {provider &&
            provider.default_price_input_per_mtok !== null &&
            provider.default_price_output_per_mtok !== null
              ? t.defaultPrices(
                  money.format(provider.default_price_input_per_mtok),
                  money.format(provider.default_price_output_per_mtok),
                )
              : t.noDefaultPrices}
          </p>
          <div className="model-prices">
            <Field label={t.priceInLabel} hint={t.priceHint} error={priceInError}>
              <Input
                inputMode="decimal"
                value={priceIn}
                placeholder={amountText(provider?.default_price_input_per_mtok)}
                onChange={(event) => setPriceIn(event.target.value)}
              />
            </Field>
            <Field label={t.priceOutLabel} hint={t.priceHint} error={priceOutError}>
              <Input
                inputMode="decimal"
                value={priceOut}
                placeholder={amountText(provider?.default_price_output_per_mtok)}
                onChange={(event) => setPriceOut(event.target.value)}
              />
            </Field>
          </div>
          {usage === null ? (
            <Callout tone="warn" title={t.usageUnreadableTitle}>
              <p>{t.usageUnreadableText}</p>
            </Callout>
          ) : null}
          {usage !== null && showUsage ? (
            <p className="t-sm" data-testid="model-usage">
              {t.usage(
                usage.month,
                money.format(usage.cost_usd),
                money.format(model.api?.monthly_limit_usd ?? limitValue ?? 0),
                usage.runs,
              )}
            </p>
          ) : null}
          {usage?.limit_reached ? (
            <Callout tone="warn" title={t.limitReachedTitle}>
              <p>{t.limitReachedText}</p>
            </Callout>
          ) : null}
        </section>
      ) : null}

      {problem ? (
        <Callout tone="error" title={problem} role="alert" />
      ) : null}
      <div className="row row--wrap">
        <Button
          variant="primary"
          loading={busy}
          disabled={pick !== null && !canSave}
          onClick={() => {
            // Never a silent dead button: without a pick it says what is missing.
            if (pick === null) setMissed(true);
            else void save();
          }}
        >
          {busy ? t.saving : (saveLabel ?? t.save)}
        </Button>
        {pick === null ? (
          <span className={missed ? "t-sm field__error" : "t-sm t-muted"} role={missed ? "alert" : undefined}>
            {t.pickOne}
          </span>
        ) : null}
      </div>
    </div>
  );
}
