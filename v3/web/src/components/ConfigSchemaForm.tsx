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
 * it, and its "remove" box (`cleared`) asks the hub to delete it. In English
 * and German (`ConfigSchemaForm.messages.ts`), following the page's locale.
 */
import { useId } from "react";
import type { MarketConfigSchema } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { configFormMessages } from "./ConfigSchemaForm.messages";
import { Field, LabeledInput, SwitchRow } from "./Field";

export type ConfigFormValue = string | number | boolean;
export type ConfigFormValues = Record<string, ConfigFormValue>;

/** Field names the schema marks required but the current values leave
 * blank — used to disable the install action until every one is filled. */

export function ConfigSchemaForm({
  schema,
  values,
  onChange,
  storedSecrets = [],
  cleared = [],
  onClearedChange,
}: {
  schema: MarketConfigSchema | null | undefined;
  values: ConfigFormValues;
  onChange: (values: ConfigFormValues) => void;
  /** Secret fields that already hold a saved value (changing settings). */
  storedSecrets?: readonly string[];
  /** Secret fields whose saved value is to be removed. */
  cleared?: readonly string[];
  onClearedChange?: (cleared: string[]) => void;
}) {
  const t = useMessages(configFormMessages);
  const formId = useId();
  const properties = schema?.properties ?? {};
  const required = new Set(schema?.required ?? []);
  const keys = Object.keys(properties);

  if (keys.length === 0) {
    return (
      <p className="t-sm t-muted">{t.nothingToSetUp}</p>
    );
  }

  function setValue(key: string, value: ConfigFormValue) {
    onChange({ ...values, [key]: value });
  }

  return (
    <div className="stack stack--3">
      {keys.map((key) => {
        const prop = properties[key] ?? {};
        const label = prop.title || key;
        const optional = !required.has(key);
        const value = values[key];
        const description = prop.description || undefined;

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
          const note = stored ? t.storedSecretHint : t.secretHint;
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
            <LabeledInput
              key={key}
              label={label}
              optional={optional}
              type="number"
              hint={description}
              value={value === undefined ? "" : String(value)}
              onChange={(event) =>
                setValue(
                  key,
                  event.target.value === "" ? "" : Number(event.target.value),
                )
              }
            />
          );
        }

        return (
          <LabeledInput
            key={key}
            label={label}
            optional={optional}
            hint={
              prop.format === "path" ? t.folderHint : description
            }
            value={typeof value === "string" ? value : ""}
            onChange={(event) => setValue(key, event.target.value)}
          />
        );
      })}
    </div>
  );
}
