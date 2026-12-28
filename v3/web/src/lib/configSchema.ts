/** Pure helpers over an add-on's config schema (issue 399 moved
 * `missingRequiredFields` here from `ConfigSchemaForm.tsx`, which exports a
 * component). */
import type { ConfigFormValue, ConfigFormValues } from "../components/ConfigSchemaForm";
import type { MarketConfigOption, MarketConfigSchema } from "./api/client";

/** The values an install form starts with: each field's `default`, except
 * for a secret, which is always typed in. */
export function configDefaults(
  schema: MarketConfigSchema | null | undefined,
): ConfigFormValues {
  const values: ConfigFormValues = {};
  for (const [key, prop] of Object.entries(schema?.properties ?? {})) {
    if (prop.default !== undefined && prop.type !== "secret") {
      values[key] = prop.default;
    }
  }
  return values;
}

export function missingRequiredFields(
  schema: MarketConfigSchema | null | undefined,
  values: ConfigFormValues,
): string[] {
  const required = schema?.required ?? [];
  return required.filter((key) => {
    const value = values[key];
    return value === undefined || value === "";
  });
}

/** The ticked values of an `ordered-list` setting (SPEC-304), in order:
 * the setting keeps them as one comma-separated string. */
export function orderedValues(value: ConfigFormValue | undefined): string[] {
  if (typeof value !== "string") return [];
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

/** The key fields an `ordered-list` choice uses (SPEC-304): `secret` is one
 * field name or a list of them; anything else names none. */
export function optionSecrets(option: MarketConfigOption): string[] {
  const named: unknown = option.secret;
  const names = Array.isArray(named) ? named : [named];
  return names.filter((name): name is string => typeof name === "string" && name !== "");
}

/** The fields a choice of an `ordered-list` setting brings along, and those
 * of them no ticked choice uses now: the form does not show the latter. A
 * field several choices use is unused only when none of them is ticked. */
export function choiceFields(
  schema: MarketConfigSchema | null | undefined,
  values: ConfigFormValues,
): { linked: Set<string>; unused: Set<string> } {
  const properties = schema?.properties ?? {};
  const linked = new Set<string>();
  const used = new Set<string>();
  for (const [key, prop] of Object.entries(properties)) {
    if (prop.format !== "ordered-list") continue;
    const on = orderedValues(values[key]);
    for (const option of prop.options ?? []) {
      for (const name of optionSecrets(option)) {
        if (!(name in properties)) continue;
        linked.add(name);
        if (on.includes(option.value)) used.add(name);
      }
    }
  }
  return { linked, unused: new Set([...linked].filter((name) => !used.has(name))) };
}

/** The fields that have to be filled in, by the key they are shown under: a
 * list whose choice needs a required key is where that key is typed. */
export function neededFields(schema: MarketConfigSchema | null | undefined): Set<string> {
  const required = new Set(schema?.required ?? []);
  return new Set(
    Object.entries(schema?.properties ?? {})
      .filter(
        ([key, prop]) =>
          required.has(key) ||
          (prop.options ?? []).some((option) =>
            optionSecrets(option).some((secret) => required.has(secret)),
          ),
      )
      .map(([key]) => key),
  );
}

/** `after`, without what was typed into fields that only a choice unticked
 * since `before` used (rc24 review B10): what the form no longer shows is
 * not sent. Such a field goes back to its saved value, or its default. */
export function dropUnusedInput(
  schema: MarketConfigSchema | null | undefined,
  before: ConfigFormValues,
  after: ConfigFormValues,
  saved: ConfigFormValues = {},
): ConfigFormValues {
  const wasUnused = choiceFields(schema, before).unused;
  const start: ConfigFormValues = { ...configDefaults(schema), ...saved };
  const kept = { ...after };
  for (const name of choiceFields(schema, after).unused) {
    if (wasUnused.has(name)) continue;
    delete kept[name];
    const value = start[name];
    if (value !== undefined) kept[name] = value;
  }
  return kept;
}

/** What an install sends (rc24 review B10): the values of the fields the
 * form shows, the defaults of those it does not, and nothing for a key or
 * number left or made empty — an empty key is no key. */
export function installValues(
  schema: MarketConfigSchema | null | undefined,
  values: ConfigFormValues,
): ConfigFormValues {
  const properties = schema?.properties ?? {};
  const { unused } = choiceFields(schema, values);
  const defaults = configDefaults(schema);
  const shown = Object.entries(values).filter(([key]) => !unused.has(key));
  const hidden = Object.entries(defaults).filter(([key]) => unused.has(key));
  return Object.fromEntries(
    [...shown, ...hidden].filter(([key, value]) => {
      const prop = properties[key];
      if (!prop) return false;
      return value !== "" || (prop.type !== "secret" && prop.type !== "number");
    }),
  );
}
