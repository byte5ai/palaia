// Reading the installer's progress (issue #656): the fixed read command run
// by a real `sh` against a stand-in log, and the parsing of what it prints.

import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { INSTALL_LOG, factsCommand, progressCommand } from "../server/commands.mjs";
import {
  blockerFromFacts,
  completeUtf8,
  parseFacts,
  parseProgress,
  stateOf,
  summarize,
} from "../server/progress.mjs";

// The log as the installer writes it while its setup page is open.
const PAGE_LOG = [
  "palaia: installing Docker ...",
  "palaia: installing Tailscale ...",
  "",
  "  ============================================================",
  "   Open   http://203.0.113.7:8420/",
  "   Code   K7QM-R2XD-9FTP",
  "   Then click 'Connect with Tailscale' and log in.",
  "  ============================================================",
  "",
].join("\n");

const DONE_LOG = `${PAGE_LOG}palaia: joined the tailnet as 100.64.0.3; palaia's address: http://palaia/
palaia: WARNING: other services: container 'web' is not running as before.
palaia: done ✓  Open http://palaia/ from any device on your tailnet to finish setup.
`;

/** The fixed command's script, pointed at a folder of stand-in files. */
function runLocally(command, dir) {
  const script = command.text
    .replace(/^sh -c '/, "")
    .replace(/'$/, "")
    .replaceAll(INSTALL_LOG, path.join(dir, "install.log"))
    .replaceAll("/run/palaia-install.pid", path.join(dir, "install.pid"))
    .replaceAll("/run/palaia-install.status", path.join(dir, "install.status"))
    // As root the command reads the log directly; the test runs as that path.
    .replace('[ "$(id -u)" = 0 ] || S="sudo -n"', "true");
  return execFileSync("sh", ["-c", script]);
}

const dirs = [];
function tmp() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-progress-"));
  dirs.push(dir);
  return dir;
}
test.after(() => {
  for (const dir of dirs) fs.rmSync(dir, { recursive: true, force: true });
});

test("the facts command runs in a plain sh and says what the server is", () => {
  const facts = parseFacts(execFileSync("sh", ["-c", factsCommand().text.slice(7, -1)]).toString());
  assert.match(facts.system, /^Linux /);
  assert.ok(["root", "sudo", "none"].includes(facts.admin));
  assert.ok(["yes", "no"].includes(facts.curl));
  assert.ok(facts.distribution);
});

test("a login without root or password-free sudo, or without curl, cannot install", () => {
  assert.match(blockerFromFacts({ admin: "none", curl: "yes", system: "Linux x86_64" }), /not root/);
  assert.match(blockerFromFacts({ admin: "root", curl: "no", system: "Linux x86_64" }), /no curl/);
  assert.match(blockerFromFacts({ admin: "root", curl: "yes", system: "FreeBSD amd64" }), /not Linux/);
  assert.equal(blockerFromFacts({ admin: "sudo", curl: "yes", system: "Linux aarch64" }), "");
});

test("the read command reports no install where there is none", () => {
  const dir = tmp();
  const p = parseProgress(runLocally(progressCommand(0), dir));
  assert.equal(p.running, false);
  assert.equal(p.status, null);
  assert.equal(p.readable, false);
  assert.equal(p.logBytes, 0);
  const { state } = stateOf({ running: p.running, status: p.status, summary: summarize(p.marks) });
  assert.equal(state, "not_started");
});

test("while the setup page is open: its address and code, state waiting_for_setup_page", () => {
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "install.log"), PAGE_LOG);
  fs.writeFileSync(path.join(dir, "install.pid"), "starting 4242\n");
  const p = parseProgress(runLocally(progressCommand(0), dir));
  assert.equal(p.running, true);
  assert.equal(p.size, Buffer.byteLength(PAGE_LOG));
  assert.equal(p.log, PAGE_LOG);
  const summary = summarize(p.marks);
  assert.equal(summary.setupPage, "http://203.0.113.7:8420/");
  assert.equal(summary.code, "K7QM-R2XD-9FTP");
  assert.equal(stateOf({ running: true, status: null, summary }).state, "waiting_for_setup_page");
});

test("a running install is recognised by its process, not only by the pid file", async () => {
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "install.log"), "palaia: installing Docker ...\n");
  // The service runs as `sh -c <runner> palaia-install …`, as get-palaia.sh starts it.
  const child = spawn("sh", ["-c", "sleep 30", "palaia-install", "x"], { stdio: "ignore" });
  try {
    fs.writeFileSync(path.join(dir, "install.pid"), `${child.pid}\n`);
    assert.equal(parseProgress(runLocally(progressCommand(0), dir)).running, true);
    // A pid file left by a process that is something else does not count.
    fs.writeFileSync(path.join(dir, "install.pid"), `${process.pid}\n`);
    assert.equal(parseProgress(runLocally(progressCommand(0), dir)).running, false);
  } finally {
    child.kill();
  }
});

test("after the install: palaia's address, warnings, exit status, state done", () => {
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "install.log"), DONE_LOG);
  fs.writeFileSync(path.join(dir, "install.status"), "0\n");
  const p = parseProgress(runLocally(progressCommand(0), dir));
  assert.equal(p.running, false);
  assert.equal(p.status, 0);
  const summary = summarize(p.marks);
  assert.equal(summary.address, "http://palaia/");
  assert.deepEqual(summary.warnings, ["WARNING: other services: container 'web' is not running as before."]);
  assert.equal(stateOf({ running: false, status: 0, summary }).state, "done");
});

test("a failed install: its errors and state failed", () => {
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "install.log"), `${PAGE_LOG}palaia: ERROR: nobody completed the setup page in time — the page is closed.\n`);
  fs.writeFileSync(path.join(dir, "install.status"), "1\n");
  const p = parseProgress(runLocally(progressCommand(0), dir));
  const summary = summarize(p.marks);
  assert.deepEqual(summary.errors, ["nobody completed the setup page in time — the page is closed."]);
  assert.equal(stateOf({ running: false, status: 1, summary }).state, "failed");
});

test("reading from an offset returns only the new part, and never half a character", () => {
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "install.log"), DONE_LOG);
  const first = Buffer.byteLength(PAGE_LOG);
  const p = parseProgress(runLocally(progressCommand(first), dir));
  assert.equal(p.log, DONE_LOG.slice(PAGE_LOG.length));
  assert.equal(p.logBytes, Buffer.byteLength(DONE_LOG) - first);
  // "✓" is three bytes: a read that ends inside it stops before it.
  const check = Buffer.from("done ✓");
  assert.equal(completeUtf8(check.subarray(0, check.length - 1)).toString(), "done ");
  assert.equal(completeUtf8(check).toString(), "done ✓");
  assert.equal(completeUtf8(Buffer.alloc(0)).length, 0);
});

test("a cloud-access approval link is passed on", () => {
  const summary = summarize("palaia: Tailscale asks to allow cloud access: https://login.tailscale.com/f/funnel?node=abc\n");
  assert.equal(summary.cloudLink, "https://login.tailscale.com/f/funnel?node=abc");
});
