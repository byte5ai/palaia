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
