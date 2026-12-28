/** Issue 1316: only a well-formed `palaia.phone/v1` snapshot is ever shown. */
import { describe, expect, it } from "vitest";

import { parsePhoneSnapshot, PHONE_SCENES, phoneCommand } from "./protocol";
import { snapshotOf } from "./testSnapshots";

const parse = (value: unknown) => parsePhoneSnapshot(JSON.stringify(value));

describe("parsePhoneSnapshot", () => {
  it.each(PHONE_SCENES)("takes what the add-on sends in %s", (scene) => {
    expect(parse(snapshotOf(scene, 7))).toMatchObject({ scene, revision: 7 });
  });

  it("keeps the known fields and nothing else", () => {
    const parsed = parse(snapshotOf("login", 3, { html: "<b>x</b>", url: "https://x.example" }));
    expect(Object.keys(parsed!).sort()).toEqual([
      "actions",
      "active",
      "browser",
      "levels",
      "packets",
      "remainingMs",
      "revision",
      "routes",
      "scene",
    ]);
  });

  const row = (length: number, value: unknown = 0) => Array(length).fill(value);
  it.each<[string, object]>([
    ["another version", { v: 2 }],
    ["a version as text", { v: "1" }],
    ["an unknown state", { scene: "<img src=x onerror=alert(1)>" }],
    ["a state named after an object's own property", { scene: "constructor" }],
    ["a negative revision", { revision: -1 }],
    ["a revision that is no whole number", { revision: 1.5 }],
    ["an unknown action", { actions: ["launch"] }],
    ["too many actions", { actions: row(50, "check") }],
    ["a browser that is not true or false", { browser: "yes" }],
    ["one route", { routes: ["active"] }],
    ["an unknown route", { routes: ["active", "toString"] }],
    ["too few levels", { levels: [row(100), row(99)] }],
    ["a level out of range", { levels: [row(100), row(100, 128)] }],
    ["a level that is no number", { levels: [row(100), row(100, "1")] }],
    ["more time than a call has", { remainingMs: 10001 }],
    ["more packets with sound than packets", { packets: 5, active: 6 }],
  ])("refuses %s", (_, change) => {
    expect(parse(snapshotOf("live", 1, change))).toBeNull();
  });

  it("refuses what is not one JSON object of a sensible size", () => {
    for (const message of ["", "{", "null", "[]", "1", '"x"', "RFB 003.008\n"]) {
      expect(parsePhoneSnapshot(message)).toBeNull();
    }
    expect(parse(snapshotOf("live", 1, { padding: "x".repeat(10_000) }))).toBeNull();
  });
});

it("a command has exactly the two fields the add-on accepts", () => {
  expect(JSON.parse(phoneCommand("call", 4))).toEqual({ action: "call", revision: 4 });
});
