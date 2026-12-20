import type { InstalledAddon } from "./api/client";

/** Which add-on updates wait, as one short value: hiding the notice holds
 * for these versions, and a newer one shows it again (issue #1215). A hash,
 * because the hub keeps at most 200 characters per notice. */
export function updatesSignature(addons: InstalledAddon[]): string {
  const text = addons
    .map((addon) => `${addon.upstream_key}=${addon.current_ref ?? ""}`)
    .sort()
    .join("\n");
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return `${addons.length}:${hash.toString(16)}`;
}
