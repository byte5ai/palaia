/**
 * Is this really the person's server? (issue #656)
 *
 * The extension sends a password or signs with a key, so before either it
 * checks the server's host key the way OpenSSH does with
 * `StrictHostKeyChecking=accept-new`, the setting the install guide uses:
 *
 *   1. The extension's own list (`known_hosts` in its state folder, OpenSSH
 *      format) decides when it names this server.
 *   2. Otherwise the person's `~/.ssh/known_hosts` decides when it names it:
 *      a key they logged in with before.
 *   3. A server neither names is new: its key is accepted and written to the
 *      extension's list, so every later connection must show the same key.
 *
 * A server that shows another key than the one on record is refused, with
 * the new key's fingerprint. Only when that exact fingerprint is passed back
 * (after the person confirmed the server was set up again) does the new key
 * replace the old one, in the extension's list only.
 *
 * When a list knows key types for the server, the connection offers only
 * those types (OpenSSH orders its host key algorithms the same way), so a
 * server cannot avoid the check by showing a key of another type.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

/** OpenSSH's fingerprint: SHA256:<base64 without padding>. */
export function fingerprint(keyBlob) {
  return `SHA256:${crypto.createHash("sha256").update(keyBlob).digest("base64").replace(/=+$/, "")}`;
}

/** The key type named at the start of an SSH public key blob. */
export function keyType(keyBlob) {
  if (!Buffer.isBuffer(keyBlob) || keyBlob.length < 4) return "";
  const len = keyBlob.readUInt32BE(0);
  if (len <= 0 || len > 64 || keyBlob.length < 4 + len) return "";
  return keyBlob.subarray(4, 4 + len).toString("ascii");
}

/** The name a known_hosts line uses for this server: host, or [host]:port. */
export function hostPattern(host, port) {
  return port === 22 ? host : `[${host}]:${port}`;
}

function globMatch(pattern, value) {
  const re = new RegExp(
    `^${pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".")}$`,
    "i",
  );
  return re.test(value);
}

function hostsFieldMatches(field, name) {
  if (field.startsWith("|1|")) {
    const [, , salt, hash] = field.split("|");
    if (!salt || !hash) return false;
    const mac = crypto.createHmac("sha1", Buffer.from(salt, "base64")).update(name).digest("base64");
    return mac === hash;
  }
  let matched = false;
  for (const raw of field.split(",")) {
    if (!raw) continue;
    if (raw.startsWith("!")) {
      if (globMatch(raw.slice(1), name)) return false;
    } else if (globMatch(raw, name)) {
      matched = true;
    }
  }
  return matched;
}

/**
 * The entries of a known_hosts text that name this server:
 * [{ type, blob (Buffer), revoked }]. Certificate authority lines are left
 * out (the extension does not check host certificates).
 */
export function entriesFor(text, host, port) {
  const name = hostPattern(host, port);
  const out = [];
  for (const line of String(text).split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const parts = trimmed.split(/\s+/);
    let marker = "";
    if (parts[0].startsWith("@")) marker = parts.shift();
    if (marker === "@cert-authority") continue;
    const [hosts, type, b64] = parts;
    if (!hosts || !type || !b64) continue;
    if (!hostsFieldMatches(hosts, name)) continue;
    let blob;
    try {
      blob = Buffer.from(b64, "base64");
    } catch {
      continue;
    }
    if (keyType(blob) !== type) continue;
    out.push({ type, blob, revoked: marker === "@revoked" });
  }
  return out;
}

/** The host key algorithms to offer for the key types a list knows. */
export function algorithmsFor(types) {
  const map = {
    "ssh-ed25519": ["ssh-ed25519"],
    "ssh-rsa": ["rsa-sha2-512", "rsa-sha2-256", "ssh-rsa"],
    "ecdsa-sha2-nistp256": ["ecdsa-sha2-nistp256"],
    "ecdsa-sha2-nistp384": ["ecdsa-sha2-nistp384"],
    "ecdsa-sha2-nistp521": ["ecdsa-sha2-nistp521"],
  };
  const algos = [];
  for (const type of types) for (const algo of map[type] || []) if (!algos.includes(algo)) algos.push(algo);
  return algos;
}

function readText(file) {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    return "";
  }
}

export class HostKeyError extends Error {
  constructor(message, { fingerprint: fp, changed = false } = {}) {
    super(message);
    this.fingerprint = fp;
    this.changed = changed;
  }
}

/**
 * The check for one connection. `plan()` before connecting (which key types
 * to offer), `verify(blob)` when the server shows its key; `outcome` says
 * what happened, for the tool's answer.
 */
export class HostKeyCheck {
  constructor({ host, port, pinFile, userKnownHosts, trustNewKey }) {
    this.host = host;
    this.port = port;
    this.pinFile = pinFile;
    this.userKnownHosts = userKnownHosts;
    this.trustNewKey = trustNewKey || "";
    this.outcome = null;
  }

  plan() {
    // Only key types the connection can ask for count; a line of another
    // kind (a security key's, say) neither decides nor blocks.
    const usable = (e) => algorithmsFor([e.type]).length > 0;
    const pinned = entriesFor(readText(this.pinFile), this.host, this.port).filter(usable);
    const known = userKnownHostsEntries(this.userKnownHosts, this.host, this.port).filter(usable);
    this.source = pinned.length ? "pinned" : known.length ? "known_hosts" : "new";
    this.entries = pinned.length ? pinned : known;
    // A revoked key stays refused whichever list decides.
    this.revoked = [...pinned, ...known].filter((e) => e.revoked);
    const types = [...new Set(this.entries.filter((e) => !e.revoked).map((e) => e.type))];
    return { serverHostKey: types.length ? algorithmsFor(types) : null };
  }

  /** True to go on, else throws HostKeyError (kept in `this.error`). */
  verify(blob) {
    const fp = fingerprint(blob);
    const type = keyType(blob);
    if (this.revoked.some((e) => e.blob.equals(blob))) {
      this.error = new HostKeyError(`the server showed a key that is marked as revoked (${fp}).`, {
        fingerprint: fp,
      });
      return false;
    }
    const good = this.entries.filter((e) => !e.revoked);
    if (good.some((e) => e.blob.equals(blob))) {
      if (this.source === "known_hosts") this.pin(type, blob);
      this.outcome = { status: this.source === "pinned" ? "known" : "known from your SSH settings", fingerprint: fp };
      return true;
    }
    if (good.length && this.trustNewKey !== fp) {
      this.error = new HostKeyError(
        `the server's identity changed: it now shows the key ${fp}, not the one on record. ` +
          "That happens when a server is set up again, but also when someone sits between you and it. " +
          "Nothing was sent to it. Ask the person whether they set this server up again (reinstalled or rebuilt it); " +
          `only if they did, call the tool again with trust_new_host_key "${fp}".`,
        { fingerprint: fp, changed: true },
      );
      return false;
    }
    this.pin(type, blob, { replace: good.length > 0 });
    this.outcome = {
      status: good.length ? "changed key accepted after confirmation" : "first connection: key remembered",
      fingerprint: fp,
    };
    return true;
  }

  pin(type, blob, { replace = false } = {}) {
    const name = hostPattern(this.host, this.port);
    const lines = readText(this.pinFile)
      .split(/\r?\n/)
      .filter((line) => line.trim())
      .filter((line) => !(replace && line.split(/\s+/)[0] === name));
    lines.push(`${name} ${type} ${blob.toString("base64")}`);
    fs.mkdirSync(path.dirname(this.pinFile), { recursive: true, mode: 0o700 });
    fs.writeFileSync(this.pinFile, `${lines.join("\n")}\n`, { mode: 0o600 });
  }
}

function userKnownHostsEntries(files, host, port) {
  const out = [];
  for (const file of files || []) out.push(...entriesFor(readText(file), host, port));
  return out;
}
