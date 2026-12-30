/**
 * SPEC-304 deliverable #2: one shared form renderer for every add-on's
 * `config_schema` — string / number / boolean / enum / secret, the fixed
 * subset the hub's install endpoint understands. Labels come straight
 * from the schema's own `title`s (jargon-free by the add-on index's own
 * convention, not by anything this component enforces). Fields the schema
 * does not require say "Optional"; required ones carry no marker
 * (system.md §2, Field). A field's `description` is its hint; its
 * `default` is filled in by the caller (`configDefaults`). A `secret` field
 * never carries its previous value back in — the hub never echoes one back
 * either. When the form changes an installed add-on's settings (issue 844),
 * `storedSecrets` names the secrets that hold a value: left empty, one keeps
 * it, and its "remove" box (`cleared`) asks the hub to delete it.
 *
 * An `ordered-list` string (SPEC-304) is a list of choices to tick and put
 * in order; the value stays one comma-separated string. A choice that needs
 * a key names that secret field, or several (`option.secret`), and they are
 * shown with the ticked choice instead of on their own; unticking it drops
 * what was typed there, unless another ticked choice uses the field. `requiredOnly`
 * leaves out what is not required: before an install the rest keeps its
 * defaults, and the owner changes it afterwards under Settings.
 */
import { useId, useState, type ReactNode } from "react";
import type { MarketConfigOption, MarketConfigSchema } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { ChevronDownIcon, ChevronUpIcon } from "../shell/icons";
import { IconButton } from "./Button";
import {
  choiceFields,
  dropUnusedInput,
  neededFields,
  optionSecrets,
  orderedValues,
} from "../lib/configSchema";
import { Field, LabeledInput, SwitchRow } from "./Field";
import { toAmount } from "./inputRules";
import { RestrictedInput } from "./RestrictedInput";
import { fieldMessages } from "./Field.messages";
import { sharedComponentsMessages } from "./SharedComponents.messages";

export type ConfigFormValue = string | number | boolean;
export type ConfigFormValues = Record<string, ConfigFormValue>;

function OrderedList({
  label,
  hint,
  optional,
  options,
  value,
  onChange,
  renderSecret,
}: {
  label: string;
  hint?: string;
  optional: boolean;
  options: MarketConfigOption[];
  value: ConfigFormValue | undefined;
  onChange: (value: string) => void;
  renderSecret: (key: string) => ReactNode;
}) {
  const t = useMessages(sharedComponentsMessages);
  const tf = useMessages(fieldMessages);
  const known = new Map(options.map((option) => [option.value, option]));
  const chosen = orderedValues(value).filter((name) => known.has(name));
  const rest = options.filter((option) => !chosen.includes(option.value));
  const rows = [...chosen.map((name) => known.get(name)!), ...rest];

  function set(next: string[]) {
    onChange(next.join(", "));
  }
  function move(index: number, by: -1 | 1) {
    const next = [...chosen];
    const [item] = next.splice(index, 1);
    next.splice(index + by, 0, item!);
    set(next);
  }

  return (
    <fieldset className="orderlist">
      <legend className="field__label">
        {label}
        {optional ? <span className="field__optional">{tf.optional}</span> : null}
      </legend>
      {hint ? <p className="field__hint">{hint}</p> : null}
      <p className="field__hint">{t.orderHint}</p>
      <ul className="orderlist__rows">
        {rows.map((option) => {
          const index = chosen.indexOf(option.value);
          const on = index >= 0;
          const title = option.title || option.value;
          return (
            <li key={option.value} className="orderlist__row" data-on={on || undefined}>
              <div className="orderlist__head">
                <label className="checkrow">
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={(event) =>
                      set(
                        event.target.checked
                          ? [...chosen, option.value]
                          : chosen.filter((name) => name !== option.value),
                      )
                    }
                  />
                  <span className="stack stack--1">
                    <span>{title}</span>
                    {option.description ? (
                      <span className="field__hint">{option.description}</span>
                    ) : null}
                  </span>
                </label>
                {on ? (
                  <span className="orderlist__move">
                    <IconButton
                      title={t.moveUp(title)}
                      disabled={index === 0}
                      onClick={() => move(index, -1)}
                    >
                      <ChevronUpIcon className="icon" />
                    </IconButton>
                    <IconButton
                      title={t.moveDown(title)}
                      disabled={index === chosen.length - 1}
                      onClick={() => move(index, 1)}
                    >
                      <ChevronDownIcon className="icon" />
                    </IconButton>
                  </span>
                ) : null}
              </div>
              {on
                ? optionSecrets(option).map((secret) => (
                    <div key={secret} className="orderlist__secret">
                      {renderSecret(secret)}
                    </div>
                  ))
                : null}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}

export function ConfigSchemaForm({
  schema,
  values,
  onChange,
  saved,
  storedSecrets = [],
  cleared = [],
  onClearedChange,
  requiredOnly = false,
  alsoShown = [],
}: {
  schema: MarketConfigSchema | null | undefined;
  values: ConfigFormValues;
  onChange: (values: ConfigFormValues) => void;
  /** The plain values in use now (changing settings). */
  saved?: ConfigFormValues;
  /** Secret fields that already hold a saved value (changing settings). */
  storedSecrets?: readonly string[];
  /** Secret fields whose saved value is to be removed. */
  cleared?: readonly string[];
  onClearedChange?: (cleared: string[]) => void;
  /** Show only the fields that have to be filled in. */
  requiredOnly?: boolean;
  /** Fields shown with `requiredOnly` though they may stay empty. */
  alsoShown?: readonly string[];
}) {
  const t = useMessages(sharedComponentsMessages);
  const formId = useId();
  const properties = schema?.properties ?? {};
  const required = new Set(schema?.required ?? []);
  const keys = Object.keys(properties);
  // Key fields shown with the choice that uses them.
  const { linked, unused } = choiceFields(schema, values);

  if (keys.length === 0) {
    return (
      <p className="t-sm t-muted">{t.nothingToSetUp}</p>
    );
  }

  function setValue(key: string, value: ConfigFormValue) {
    onChange({ ...values, [key]: value });
  }

  function renderField(key: string): ReactNode {
    const prop = properties[key] ?? {};
    const label = prop.title || key;
    const optional = !required.has(key);
    const value = values[key];
    const description = prop.description || undefined;

    if (prop.format === "ordered-list" && prop.options && prop.options.length > 0) {
      return (
        <OrderedList
          key={key}
          label={label}
          hint={description}
          optional={optional}
          options={prop.options}
          value={value}
          onChange={(next) => onChange(dropUnusedInput(schema, values, { ...values, [key]: next }, saved))}
          renderSecret={renderField}
        />
      );
    }

    if (prop.type === "boolean") {
      return (
        <SwitchRow
          key={key}
          label={label}
          consequence={description}
          checked={Boolean(value)}
          onChange={(checked) => setValue(key, checked)}
        />
      );
    }

    if (prop.enum && prop.enum.length > 0) {
      const selectId = `${formId}-${key}`;
      return (
        <Field
          key={key}
          label={label}
          hint={description}
          optional={optional}
          controlId={selectId}
        >
          <select
            id={selectId}
            className="input"
            value={typeof value === "string" ? value : ""}
            onChange={(event) => setValue(key, event.target.value)}
          >
            <option value="" disabled>
              {t.chooseOne}
            </option>
            {prop.enum.map((choice) => (
              <option key={choice} value={choice}>
                {choice}
              </option>
            ))}
          </select>
        </Field>
      );
    }

    if (prop.type === "secret") {
      const stored = storedSecrets.includes(key);
      const removing = cleared.includes(key);
      const note = stored ? t.storedSecretHint : t.secretSaved;
      const input = (
        <LabeledInput
          key={key}
          label={label}
          optional={optional}
          type="password"
          autoComplete="off"
          hint={description ? `${description} ${note}` : note}
          value={typeof value === "string" && !removing ? value : ""}
          disabled={removing}
          onChange={(event) => setValue(key, event.target.value)}
        />
      );
      if (!stored || !onClearedChange) return input;
      return (
        <div key={key} className="stack stack--2">
          {input}
          <label className="checkrow">
            <input
              type="checkbox"
              checked={removing}
              onChange={(event) => {
                const others = cleared.filter((name) => name !== key);
                onClearedChange(event.target.checked ? [...others, key] : others);
                if (event.target.checked) setValue(key, "");
              }}
            />
            <span>{t.removeStored}</span>
          </label>
        </div>
      );
    }

    if (prop.type === "number") {
      return (
        <SchemaNumber
          key={key}
          label={label}
          optional={optional}
          hint={description}
          value={value}
          onValue={(next) => setValue(key, next)}
        />
      );
    }

    return (
      <LabeledInput
        key={key}
        label={label}
        optional={optional}
        hint={
          prop.format === "path"
            ? t.pathHint
            : description
        }
        value={typeof value === "string" ? value : ""}
        onChange={(event) => setValue(key, event.target.value)}
      />
    );
  }

  // A linked key field stays on its own only while it holds a saved value
  // its choice no longer shows, so it can still be removed.
  const shown = keys.filter(
    (key) => !linked.has(key) || (storedSecrets.includes(key) && unused.has(key)),
  );

  const asked = neededFields(schema);
  const needed = shown.filter((key) => asked.has(key) || alsoShown.includes(key));
  return (
    <div className="stack stack--3">{(requiredOnly ? needed : shown).map(renderField)}</div>
  );
}

/** A number of any kind: an add-on's schema names no range. */
function SchemaNumber({
  value,
  onValue,
  ...rest
}: {
  label: string;
  optional: boolean;
  hint?: ReactNode;
  value: ConfigFormValue | undefined;
  onValue: (value: number | "") => void;
}) {
  const t = useMessages(fieldMessages);
  const read = (typed: string): number | "" => {
    const number = Number(typed.replace(",", "."));
    return typed.trim() === "" || Number.isNaN(number) ? "" : number;
  };
  // What is typed, so "2." does not turn into "2" on the way to "2.5".
  const [text, setText] = useState(value === undefined ? "" : String(value));
  const shown = read(text) === (value ?? "") ? text : String(value ?? "");
  return (
    <RestrictedInput
      inputMode="decimal"
      {...rest}
      needed={!rest.optional}
      convert={(raw) => (/^\s*-/.test(raw) ? "-" : "") + toAmount(raw)}
      problem={(typed) => (read(typed) === "" ? t.number : undefined)}
      value={shown}
      onValue={(next) => {
        setText(next);
        onValue(read(next));
      }}
    />
  );
}
