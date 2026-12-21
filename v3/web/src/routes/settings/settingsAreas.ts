import { type Locale, messagesFor } from "../../lib/i18n";
import { settingsAreasMessages } from "./settingsAreas.messages";

type AreaKey = Exclude<keyof (typeof settingsAreasMessages.byLocale)["en"], "navLabel">;

const AREAS: { to: string; key: AreaKey; end?: boolean }[] = [
  { to: "/settings", key: "general", end: true },
  { to: "/settings/access", key: "access" },
  { to: "/settings/network", key: "network" },
  { to: "/settings/devices", key: "devices" },
  { to: "/settings/backups", key: "backups" },
  { to: "/settings/credentials", key: "credentials" },
  { to: "/settings/telegram", key: "telegram" },
  { to: "/settings/ai-tools", key: "aiTools" },
  { to: "/settings/model", key: "model" },
  { to: "/settings/advanced", key: "advanced" },
  { to: "/settings/activity", key: "activity" },
  { to: "/settings/updates", key: "updates" },
  { to: "/settings/about", key: "about" },
];

/** The areas of Settings, in navigation order. Each one is a route under
 * `/settings` (`routes/index.tsx`); a test keeps the two lists equal.
 * `label` is the area's name in `locale` (English by default). */
export function settingsAreas(
  locale: Locale = "en",
): { to: string; label: string; end?: boolean }[] {
  const t = messagesFor(settingsAreasMessages, locale);
  return AREAS.map(({ to, key, end }) => ({ to, label: t[key], ...(end ? { end } : {}) }));
}

/** The areas with their English names. */
export const SETTINGS_AREAS = settingsAreas("en");
