/**
 * The name of each access mode, everywhere in the dashboard (the config
 * values stay locked/cloud/open). A module of its own, free of React and the
 * API client, so the docs site's connect pages read the same names
 * (`v3/site/docs/scripts/lib/extract.mjs`, issue 1053). `mode.ts` re-exports it.
 */
import type { HubMode } from "./clients";

export const MODE_LABEL: Record<HubMode, string> = {
  locked: "Private",
  cloud: "Cloud",
  open: "Public",
};
