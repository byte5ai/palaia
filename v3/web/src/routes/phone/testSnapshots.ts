/**
 * What the real controller of byte5ai/palaia-phone 0.0.1-beta.3 sends in each
 * state: `phone.controller.Controller.view()`, read out state by state, with
 * the levels left out (`snapshotOf` fills them in).
 */
import { LEVEL_POINTS, type PhoneScene } from "./protocol";

type Recorded = [actions: string[], browser: boolean, routes: [string, string], more?: object];

const CALLED = { remainingMs: 0, packets: 498, active: 200 };

export const RECORDED: Record<PhoneScene, Recorded> = {
  first: [["check"], false, ["waiting", "waiting"]],
  checking: [[], false, ["waiting", "waiting"]],
  out: [[], false, ["waiting", "tone"]],
  in: [[], false, ["tone", "waiting"]],
  sip: [[], false, ["checked", "checked"]],
  failed: [["check"], false, ["waiting", "waiting"]],
  sip_failed: [["check"], false, ["checked", "checked"]],
  muted_device: [["check"], false, ["waiting", "waiting"]],
  login: [["firefox", "check", "chromium"], false, ["checked", "checked"]],
  browser_failed: [["firefox", "check", "chromium"], false, ["checked", "checked"]],
  voice: [[], true, ["waiting", "waiting"]],
  mute: [[], true, ["inactive", "active"]],
  extra: [[], true, ["check", "check"]],
  devices: [[], true, ["waiting", "waiting"]],
  ready: [["call"], true, ["active", "active"]],
  starting: [["stop"], true, ["waiting", "waiting"]],
  live: [["stop"], true, ["sent", "signal"], { remainingMs: 6400, packets: 172, active: 90 }],
  stopping: [[], true, ["sent", "signal"], { remainingMs: 6000, packets: 180, active: 92 }],
  stopped: [["call"], true, ["ended", "ended"]],
  done: [["call"], true, ["sent", "received"], CALLED],
  silent: [["call"], true, ["sent", "silent"], { ...CALLED, active: 0 }],
  brief: [["call"], true, ["sent", "brief"], { ...CALLED, active: 3 }],
  drop: [["retry"], true, ["sent", "drop"], { remainingMs: 0, packets: 60, active: 20 }],
  loss: [["call"], true, ["sent", "loss"], { remainingMs: 0, packets: 300, active: 20 }],
  connection: [["call"], true, ["waiting", "waiting"]],
};

/** One message as the add-on sends it, parsed. */
export function snapshotOf(scene: PhoneScene, revision = 0, more: object = {}) {
  const [actions, browser, routes, rest] = RECORDED[scene];
  return {
    v: 1,
    revision,
    scene,
    actions,
    browser,
    levels: [Array<number>(LEVEL_POINTS).fill(0), Array<number>(LEVEL_POINTS).fill(0)],
    packets: 0,
    active: 0,
    remainingMs: 10000,
    routes,
    ...rest,
    ...more,
  };
}
