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
