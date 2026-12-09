/** Plain wording for the admin journal (Settings › Activity, SPEC-703). */

/** `palaia_settings_set` → "settings set". */
export function toolLabel(tool: string): string {
  return tool.replace(/^palaia_/, "").replace(/_/g, " ");
}

/** The arguments in one line, as the journal stored them (secrets hidden). */
export function argumentsLine(args: Record<string, unknown>): string {
  return Object.entries(args)
    .map(([key, value]) => `${key}: ${typeof value === "string" ? value : JSON.stringify(value)}`)
    .join(" · ");
}
