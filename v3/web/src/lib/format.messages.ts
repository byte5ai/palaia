/**
 * How long ago something happened (`timeAgo` in `format.ts`), relative times
 * (`formatRelative`) and spoken durations (`spokenDuration`), in every
 * language — see `i18n.ts`.
 */
import { defineMessages } from "./i18n";

export const formatMessages = defineMessages("format", {
  en: {
    justNow: "just now",
    minutesAgo: (n: number) => `${n} min ago`,
    hoursAgo: (n: number) => `${n} h ago`,
    daysAgo: (n: number) => `${n} d ago`,
    lessThanAMinute: "less than a minute",
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    days: (n: number) => `${n} d`,
    inFuture: (amount: string) => `in ${amount}`,
    inPast: (amount: string) => `${amount} ago`,
    // A unit of a compact duration ("10m16s"): d, h, m or s.
    durationUnit: (unit: string) => (unit === "m" ? "min" : unit),
  },
  de: {
    justNow: "gerade eben",
    minutesAgo: (n: number) => `vor ${n} Min.`,
    hoursAgo: (n: number) => `vor ${n} Std.`,
    daysAgo: (n: number) => `vor ${n} ${n === 1 ? "Tag" : "Tagen"}`,
    lessThanAMinute: "weniger als einer Minute",
    minutes: (n: number) => `${n} Min.`,
    hours: (n: number) => `${n} Std.`,
    days: (n: number) => `${n} ${n === 1 ? "Tag" : "Tagen"}`,
    inFuture: (amount: string) => `in ${amount}`,
    inPast: (amount: string) => `vor ${amount}`,
    durationUnit: (unit: string) =>
      unit === "m" ? "Min." : unit === "h" ? "Std." : unit === "d" ? "Tg." : unit,
  },
  es: {
    justNow: "justo ahora",
    minutesAgo: (n: number) => `hace ${n} min`,
    hoursAgo: (n: number) => `hace ${n} h`,
    daysAgo: (n: number) => `hace ${n} ${n === 1 ? "día" : "días"}`,
    lessThanAMinute: "menos de un minuto",
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    days: (n: number) => `${n} ${n === 1 ? "día" : "días"}`,
    inFuture: (amount: string) => `en ${amount}`,
    inPast: (amount: string) => `hace ${amount}`,
    durationUnit: (unit: string) => (unit === "m" ? "min" : unit),
  },
  fr: {
    justNow: "à l'instant",
    minutesAgo: (n: number) => `il y a ${n} min`,
    hoursAgo: (n: number) => `il y a ${n} h`,
    daysAgo: (n: number) => `il y a ${n} ${n <= 1 ? "jour" : "jours"}`,
    lessThanAMinute: "moins d'une minute",
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    days: (n: number) => `${n} ${n <= 1 ? "jour" : "jours"}`,
    inFuture: (amount: string) => `dans ${amount}`,
    inPast: (amount: string) => `il y a ${amount}`,
    durationUnit: (unit: string) => (unit === "m" ? "min" : unit === "d" ? "j" : unit),
  },
  it: {
    justNow: "proprio ora",
    minutesAgo: (n: number) => `${n} min fa`,
    hoursAgo: (n: number) => `${n} h fa`,
    daysAgo: (n: number) => `${n} ${n === 1 ? "giorno" : "giorni"} fa`,
    lessThanAMinute: "meno di un minuto",
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    days: (n: number) => `${n} ${n === 1 ? "giorno" : "giorni"}`,
    inFuture: (amount: string) => `tra ${amount}`,
    inPast: (amount: string) => `${amount} fa`,
    durationUnit: (unit: string) => (unit === "m" ? "min" : unit === "d" ? "g" : unit),
  },
});
