// Which host keys count for a server (issue #656): the known_hosts reading
// behind the extension's check of the server's identity.

import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import ssh2 from "ssh2";

import { HostKeyCheck, algorithmsFor, entriesFor, fingerprint, hostPattern, keyType } from "../server/hostkeys.mjs";

const { utils } = ssh2;

function pub() {
  return utils.parseKey(utils.generateKeyPairSync("ed25519").public).getPublicSSH();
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
