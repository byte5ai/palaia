// Which host keys count for a server (issue #656): the known_hosts reading
// behind the extension's check of the server's identity.

import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import ssh2 from "ssh2";

import { ed25519KeyPair } from "./keys.mjs";

import {
  HostKeyCheck,
  algorithmsFor,
  entriesFor,
  fingerprint,
  hostPattern,
  keyType,
  withLock,
} from "../server/hostkeys.mjs";

const { utils } = ssh2;

function pub() {
  return utils.parseKey(ed25519KeyPair().public).getPublicSSH();
}
function line(hosts, blob, marker = "") {
  return `${marker ? `${marker} ` : ""}${hosts} ${keyType(blob)} ${blob.toString("base64")}`;
}
function hashed(name) {
  const salt = crypto.randomBytes(20);
  const mac = crypto.createHmac("sha1", salt).update(name).digest("base64");
  return `|1|${salt.toString("base64")}|${mac}`;
}

test("fingerprints and key types read like OpenSSH's", () => {
  const blob = pub();
  assert.equal(keyType(blob), "ssh-ed25519");
  assert.match(fingerprint(blob), /^SHA256:[A-Za-z0-9+/]{43}$/);
  assert.equal(hostPattern("example.com", 22), "example.com");
  assert.equal(hostPattern("example.com", 2222), "[example.com]:2222");
});

test("plain, hashed, wildcard and port-specific lines name the right server", () => {
  const a = pub();
  const b = pub();
  const c = pub();
  const text = [
    "# a comment",
    line("other.example,203.0.113.7", a),
    line(hashed("203.0.113.8"), b),
    line("*.example.net,!bad.example.net", c),
    line("[203.0.113.7]:2222", b),
  ].join("\n");
  assert.deepEqual(entriesFor(text, "203.0.113.7", 22).map((e) => e.blob), [a]);
  assert.deepEqual(entriesFor(text, "203.0.113.8", 22).map((e) => e.blob), [b]);
  assert.deepEqual(entriesFor(text, "203.0.113.7", 2222).map((e) => e.blob), [b]);
  assert.deepEqual(entriesFor(text, "srv.example.net", 22).map((e) => e.blob), [c]);
  assert.deepEqual(entriesFor(text, "bad.example.net", 22), []);
  assert.deepEqual(entriesFor(text, "203.0.113.9", 22), []);
});

test("certificate authority lines are left out; revoked keys are marked", () => {
  const a = pub();
  const text = [line("host.example", a, "@cert-authority"), line("host.example", a, "@revoked")].join("\n");
  const entries = entriesFor(text, "host.example", 22);
  assert.equal(entries.length, 1);
  assert.equal(entries[0].revoked, true);
});

test("the host name is matched without regard to case, in plain and hashed lines alike", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-hostkeys-"));
  try {
    const a = pub();
    const known = path.join(dir, "known_hosts");
    // OpenSSH writes the lowercased name; the settings may hold another spelling.
    fs.writeFileSync(known, `${line(hashed("srv.example.com"), a)}\n${line("[other.example.com]:2222", a)}\n`);
    for (const [host, port] of [["SRV.Example.COM", 22], ["Other.Example.com", 2222]]) {
      const check = new HostKeyCheck({ host, port, pinFile: path.join(dir, "pins"), userKnownHosts: [known] });
      check.plan();
      assert.equal(check.source, "known_hosts", host);
      assert.equal(check.verify(pub()), false, `${host}: another key is refused`);
      assert.match(check.error.message, /identity changed/);
    }
    assert.equal(fs.existsSync(path.join(dir, "pins")), false, "nothing was remembered");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("a list that names the server in a way the check cannot use, or cannot be read, stops it", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-hostkeys-"));
  try {
    const a = pub();
    const known = path.join(dir, "known_hosts");
    const plan = (acceptKey) =>
      new HostKeyCheck({ host: "host.example", port: 22, pinFile: path.join(dir, "pins"), userKnownHosts: [known], acceptKey }).plan();
    for (const [text, why] of [
      [line("host.example", a, "@cert-authority"), /certificate authority/],
      [`host.example sk-ssh-ed25519@openssh.com ${a.toString("base64")}`, /key of type sk-ssh-ed25519@openssh.com/],
      ["host.example ssh-ed25519 AAAA", /line that cannot be read/],
    ]) {
      fs.writeFileSync(known, `${text}\n`);
      assert.throws(() => plan(), why);
      assert.throws(() => plan(fingerprint(a)), why, "a fingerprint in the settings does not skip it");
    }
    // A plain key next to them decides as before.
    fs.writeFileSync(known, `${line("host.example", a, "@cert-authority")}\n${line("host.example", a)}\n`);
    assert.deepEqual(plan().serverHostKey, ["ssh-ed25519"]);
    // A list that is not there is empty; one that cannot be read is not.
    fs.rmSync(known);
    assert.equal(plan().serverHostKey, null);
    fs.mkdirSync(known);
    assert.throws(() => plan(), /cannot be read/);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("a revoked key is refused even when nothing else names the server", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-hostkeys-"));
  try {
    const a = pub();
    const known = path.join(dir, "known_hosts");
    fs.writeFileSync(known, `${line("host.example", a, "@revoked")}\n`);
    const check = new HostKeyCheck({ host: "host.example", port: 22, pinFile: path.join(dir, "pins"), userKnownHosts: [known] });
    check.plan();
    assert.equal(check.verify(a), false);
    assert.match(check.error.message, /revoked/);
    assert.equal(fs.existsSync(path.join(dir, "pins")), false, "nothing was remembered");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("known key types narrow what the connection asks the server for", () => {
  assert.deepEqual(algorithmsFor(["ssh-ed25519"]), ["ssh-ed25519"]);
  assert.deepEqual(algorithmsFor(["ssh-rsa"]), ["rsa-sha2-512", "rsa-sha2-256", "ssh-rsa"]);
  assert.deepEqual(algorithmsFor(["sk-ssh-ed25519@openssh.com"]), []);
});

function scratch() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-hostkeys-"));
}
function check(dir, opts = {}) {
  const c = new HostKeyCheck({
    host: "host.example",
    port: 22,
    pinFile: path.join(dir, "state", "known_hosts"),
    userKnownHosts: [path.join(dir, "ssh", "known_hosts")],
    ...opts,
  });
  c.plan();
  return c;
}
function pinned(dir) {
  const file = path.join(dir, "state", "known_hosts");
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8").split("\n").filter(Boolean) : [];
}

test("a list that is a link to nothing is not an empty list (#1093)", () => {
  const dir = scratch();
  try {
    fs.mkdirSync(path.join(dir, "ssh"));
    fs.mkdirSync(path.join(dir, "state"));
    // The person's known_hosts links to a file that is gone (a dotfiles folder not mounted, say).
    fs.symlinkSync(path.join(dir, "elsewhere", "known_hosts"), path.join(dir, "ssh", "known_hosts"));
    assert.throws(() => check(dir), /link to something that is not there/);
    fs.rmSync(path.join(dir, "ssh", "known_hosts"));
    // The same for a folder on the way, and for the extension's own list.
    fs.rmSync(path.join(dir, "ssh"), { recursive: true });
    fs.symlinkSync(path.join(dir, "gone"), path.join(dir, "ssh"));
    assert.throws(() => check(dir), /link to something that is not there/);
    fs.rmSync(path.join(dir, "ssh"));
    fs.symlinkSync(path.join(dir, "gone"), path.join(dir, "state", "known_hosts"));
    assert.throws(() => check(dir), /link to something that is not there/);
    // A file that is simply not there is an empty list, as before.
    fs.rmSync(path.join(dir, "state", "known_hosts"));
    assert.equal(check(dir).source, "new");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("two first connections at once: the second is checked against the first's key (#1093)", () => {
  const dir = scratch();
  try {
    const a = pub();
    const b = pub();
    // Both looked before either remembered anything: both see a new server.
    const first = check(dir);
    const second = check(dir);
    const same = check(dir);
    assert.equal(first.source, "new");
    assert.equal(second.source, "new");
    assert.equal(first.verify(a), true);
    assert.equal(second.verify(b), false, "a different second key is refused");
    assert.match(second.error.message, /identity changed/);
    assert.equal(same.verify(a), true, "the same key is fine");
    assert.equal(same.outcome.status, "known");
    assert.deepEqual(pinned(dir), [line("host.example", a)]);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("the list is replaced as a whole, never rewritten in place (#1093)", () => {
  const dir = scratch();
  try {
    const a = pub();
    const pins = path.join(dir, "state", "known_hosts");
    fs.mkdirSync(path.dirname(pins));
    fs.writeFileSync(pins, `${line("other.example", a)}\n`);
    // A second name for the same file sees an in-place write, not a rename.
    fs.linkSync(pins, path.join(dir, "state", "old-name"));
    assert.equal(check(dir).verify(pub()), true);
    assert.equal(pinned(dir).length, 2);
    assert.equal(fs.readFileSync(path.join(dir, "state", "old-name"), "utf8"), `${line("other.example", a)}\n`);
    assert.equal(fs.statSync(pins).mode & 0o777, 0o600);
    assert.deepEqual(
      fs.readdirSync(path.join(dir, "state")).sort(),
      ["known_hosts", "old-name"],
      "no temporary file or lock is left behind",
    );
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("the list's lock is shared with other processes, and a dead holder's lock is taken over (#1093)", async () => {
  const dir = scratch();
  try {
    const lock = path.join(dir, "known_hosts.lock");
    // Another process holds the lock for a moment.
    const holder = spawn(
      process.execPath,
      ["-e", "const fs=require('fs');fs.writeFileSync(process.argv[1],'x',{flag:'wx'});console.log('held');" +
        "setTimeout(()=>fs.rmSync(process.argv[1]),700)", lock],
      { stdio: ["ignore", "pipe", "inherit"] },
    );
    await new Promise((resolve) => holder.stdout.once("data", resolve));
    const start = Date.now();
    assert.equal(withLock(lock, () => "ran"), "ran");
    assert.ok(Date.now() - start >= 400, "it waited for the other process");
    await new Promise((resolve) => holder.on("exit", resolve));
    // A lock nobody releases: given up after the wait, with a plain message.
    fs.writeFileSync(lock, "1");
    assert.throws(() => withLock(lock, () => "ran", { waitMs: 200 }), /another connection of the extension/);
    // An old one (its process died holding it) is taken over.
    const old = new Date(Date.now() - 60000);
    fs.utimesSync(lock, old, old);
    assert.equal(withLock(lock, () => "ran", { waitMs: 200 }), "ran");
    assert.equal(fs.existsSync(lock), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

/**
 * `withLock` on `lock` with a 300 ms wait, in a child process: the lock loop
 * blocks its thread, so a loop that never ends must not take the test run
 * with it. Returns { status, out, ms }, status null when it was stopped.
 */
function lockInChild(lock) {
  const url = new URL("../server/hostkeys.mjs", import.meta.url).href;
  const script =
    `import { withLock } from ${JSON.stringify(url)};` +
    "try { console.log(withLock(process.argv[1], () => 'ran', { waitMs: 300 })); }" +
    "catch (err) { console.log(`${err.constructor.name}: ${err.message}`); process.exitCode = 3; }";
  const start = Date.now();
  const res = spawnSync(process.execPath, ["--input-type=module", "-e", script, lock], {
    encoding: "utf8",
    timeout: 5000,
  });
  return { status: res.status, out: res.stdout + res.stderr, ms: Date.now() - start };
}

test("a lock path that cannot be used ends with a message instead of spinning forever (#1182)", () => {
  const dir = scratch();
  try {
    // A link that points nowhere: the exclusive open says the path exists,
    // stat (following the link) says it does not.
    const dangling = path.join(dir, "dangling.lock");
    fs.symlinkSync(path.join(dir, "nowhere"), dangling);
    let res = lockInChild(dangling);
    assert.equal(res.status, 3, `stopped after ${res.ms} ms: ${res.out}`);
    assert.match(res.out, /HostKeyError: .*is not a lock file of the extension.*Nothing was sent/);
    assert.equal(fs.lstatSync(dangling).isSymbolicLink(), true, "the link is left alone");
    // A folder in its place.
    const folder = path.join(dir, "folder.lock");
    fs.mkdirSync(folder);
    res = lockInChild(folder);
    assert.equal(res.status, 3, `stopped after ${res.ms} ms: ${res.out}`);
    assert.match(res.out, /HostKeyError: .*is not a lock file of the extension/);
    // A stale lock in a folder where it cannot be removed (root can remove it anyway).
    if (process.getuid?.() !== 0 && process.platform !== "win32") {
      const locked = path.join(dir, "readonly");
      fs.mkdirSync(locked);
      const stale = path.join(locked, "known_hosts.lock");
      fs.writeFileSync(stale, "1");
      const old = new Date(Date.now() - 60000);
      fs.utimesSync(stale, old, old);
      fs.chmodSync(locked, 0o500);
      try {
        res = lockInChild(stale);
      } finally {
        fs.chmodSync(locked, 0o700);
      }
      assert.equal(res.status, 3, `stopped after ${res.ms} ms: ${res.out}`);
      assert.match(res.out, /HostKeyError: .*could not be removed \(EACCES\)/);
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("an accepted fingerprint is bound to the reported change and used up (#1093)", () => {
  const dir = scratch();
  try {
    const k1 = pub();
    const k2 = pub();
    const pins = path.join(dir, "state", "known_hosts");
    fs.mkdirSync(path.dirname(pins));
    const record = (blob, port = 22) => fs.writeFileSync(pins, `${line(hostPattern("host.example", port), blob)}\n`);

    // A fingerprint in the settings before any change was reported accepts nothing.
    record(k1);
    let c = check(dir, { acceptKey: fingerprint(k2) });
    assert.equal(c.verify(k2), false);
    assert.match(c.error.message, /does not belong to a change/);

    // Reported for port 22: it does not accept the same key on another port.
    c = check(dir);
    assert.equal(c.verify(k2), false);
    assert.match(c.error.message, /identity changed/);
    record(k1, 2222);
    c = check(dir, { port: 2222, acceptKey: fingerprint(k2) });
    assert.equal(c.verify(k2), false);
    assert.match(c.error.message, /does not belong to a change/);

    // Nor when the key on record is no longer the one the report named.
    const k0 = pub();
    record(k0);
    c = check(dir, { acceptKey: fingerprint(k2) });
    assert.equal(c.verify(k2), false);
    assert.match(c.error.message, /does not belong to a change/);

    // The reported change itself is accepted once.
    record(k1);
    c = check(dir);
    assert.equal(c.verify(k2), false);
    c = check(dir, { acceptKey: fingerprint(k2) });
    assert.equal(c.verify(k2), true, c.error && c.error.message);
    assert.equal(c.outcome.status, "changed key accepted from the extension's settings");
    assert.deepEqual(pinned(dir), [line("host.example", k2)]);

    // Used up: the same change again (the old key back on record) is not accepted by the field left filled.
    record(k1);
    c = check(dir, { acceptKey: fingerprint(k2) });
    assert.equal(c.verify(k2), false);
    assert.match(c.error.message, /does not belong to a change/);
    assert.deepEqual(pinned(dir), [line("host.example", k1)]);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
