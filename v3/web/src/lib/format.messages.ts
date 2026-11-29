/**
 * How long ago something happened (`timeAgo` in `format.ts`), in English and
 * German — see `i18n.ts`.
 */
import { defineMessages } from "./i18n";

export const formatMessages = defineMessages("format", {
  en: {
    justNow: "just now",
    minutesAgo: (n: number) => `${n} min ago`,
    hoursAgo: (n: number) => `${n} h ago`,
    daysAgo: (n: number) => `${n} d ago`,
  },
  de: {
    justNow: "gerade eben",
    minutesAgo: (n: number) => `vor ${n} Min.`,
    hoursAgo: (n: number) => `vor ${n} Std.`,
    daysAgo: (n: number) => `vor ${n} ${n === 1 ? "Tag" : "Tagen"}`,
  },
});
