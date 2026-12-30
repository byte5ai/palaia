import { describe, expect, it } from "vitest";

import { fromCron, isIncomplete, toCron } from "./agentSchedule";

describe("an agent's schedule (issue 1377)", () => {
  it.each([
    [[], "none"],
    [["0 * * * *"], "hourly"],
    [["5 7 * * *"], "daily"],
    [["30 16 * * 1-5"], "workdays"],
    [["0 9 * * 1"], "weekly"],
    [["0 9 * * 0"], "weekly"],
    [["*/5 8-18 * * 1-5"], "custom"],
    [["0 7 1 * *"], "custom"],
    [["@daily"], "custom"],
    [["0 7 * * *", "0 19 * * *"], "custom"],
  ])("%j is %s and comes back unchanged", (lines, kind) => {
    const schedule = fromCron(lines);
    expect(schedule.kind).toBe(kind);
    expect(toCron(schedule)).toEqual(lines);
    expect(isIncomplete(schedule)).toBe(false);
  });

  it("counts Monday first, unlike cron", () => {
    expect(fromCron(["5 9 * * 1"])).toMatchObject({ weekday: 0, time: "09:05" });
    expect(fromCron(["0 9 * * 7"]).weekday).toBe(6);
  });

  it("needs a time, or a line", () => {
    expect(isIncomplete({ kind: "daily", time: "", weekday: 0, lines: "" })).toBe(true);
    expect(isIncomplete({ kind: "custom", time: "07:00", weekday: 0, lines: " \n" })).toBe(true);
  });
});
