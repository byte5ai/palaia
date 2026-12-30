/**
 * When an agent runs, as a person chooses it, to and from the cron lines the
 * hub keeps (issue 1377). What no choice here covers stays as it is: "custom",
 * with its lines.
 */

export type ScheduleKind = "none" | "hourly" | "daily" | "workdays" | "weekly" | "custom";

export interface AgentSchedule {
  kind: ScheduleKind;
  /** "HH:MM", for every kind with a time of day. */
  time: string;
  /** 0 is Monday, for `weekly`. */
  weekday: number;
  /** Cron lines, for `custom`. */
  lines: string;
}

export const NO_SCHEDULE: AgentSchedule = { kind: "none", time: "07:00", weekday: 0, lines: "" };

export function fromCron(schedules: string[]): AgentSchedule {
  if (schedules.length === 0) return NO_SCHEDULE;
  const custom: AgentSchedule = { ...NO_SCHEDULE, kind: "custom", lines: schedules.join("\n") };
  if (schedules.length > 1) return custom;
  const line = schedules[0]!.trim();
  if (line === "0 * * * *") return { ...NO_SCHEDULE, kind: "hourly" };
  const found = /^(\d{1,2}) (\d{1,2}) \* \* (\*|1-5|[0-7])$/.exec(line);
  if (!found) return custom;
  const [, minute, hour, days] = found as unknown as [string, string, string, string];
  const time = `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`;
  if (days === "*") return { ...NO_SCHEDULE, kind: "daily", time };
  if (days === "1-5") return { ...NO_SCHEDULE, kind: "workdays", time };
  // Cron counts from Sunday, which is 0 or 7.
  return { ...NO_SCHEDULE, kind: "weekly", time, weekday: (Number(days) + 6) % 7 };
}

export function toCron({ kind, time, weekday, lines }: AgentSchedule): string[] {
  const [hour = "", minute = ""] = time.split(":");
  const at = `${Number(minute)} ${Number(hour)} * *`;
  switch (kind) {
    case "none":
      return [];
    case "hourly":
      return ["0 * * * *"];
    case "daily":
      return [`${at} *`];
    case "workdays":
      return [`${at} 1-5`];
    case "weekly":
      return [`${at} ${(weekday + 1) % 7}`];
    case "custom":
      return lines
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
  }
}

/** Whether something the choice needs is still empty. */
export function isIncomplete(schedule: AgentSchedule): boolean {
  if (schedule.kind === "none" || schedule.kind === "hourly") return false;
  return schedule.kind === "custom" ? toCron(schedule).length === 0 : !/^\d\d:\d\d/.test(schedule.time);
}
