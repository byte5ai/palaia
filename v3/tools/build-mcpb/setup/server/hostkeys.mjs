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
 * the new key's fingerprint. Only when the person enters that exact
 * fingerprint in the extension's settings (`accept_host_key`, a field the
 * model in the chat cannot set) does the new key replace the old one, in the
 * extension's list only.
 *
 * A list that names the server in a way this check cannot use (a
 * certificate authority, a key type it does not offer, a broken line) or
 * that cannot be read stops the connection before anything is sent: the
 * server is not new, so accepting its key as new would skip the person's
 * own trust decision.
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

/**
 * The name a known_hosts line uses for this server: host, or [host]:port.
 * Lowercase, as OpenSSH lowercases the host name before it looks it up (and
 * before it hashes it for a `|1|` line).
 */
export function hostPattern(host, port) {
  const name = String(host).toLowerCase();
  return port === 22 ? name : `[${name}]:${port}`;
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
 * What a known_hosts text says about this server: `entries`, the plain keys
 * that name it ([{ type, blob (Buffer), revoked }]), and `unusable`, a short
 * reason for each line that names it but that this check cannot use (a
 * certificate authority, a key type it does not offer, a broken line).
 */
export function scanKnownHosts(text, host, port) {
  const name = hostPattern(host, port);
  const entries = [];
  const unusable = [];
  for (const line of String(text).split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const parts = trimmed.split(/\s+/);
    let marker = "";
    if (parts[0].startsWith("@")) marker = parts.shift();
    const [hosts, type, b64] = parts;
    if (!hosts || !hostsFieldMatches(hosts, name)) continue;
    if (marker === "@cert-authority") {
      unusable.push("a certificate authority");
      continue;
    }
    if (marker && marker !== "@revoked") {
      unusable.push(`a line marked ${marker}`);
      continue;
    }
    if (type && !algorithmsFor([type]).length) {
      // A revoked key of a type the connection never asks for cannot show up.
      if (marker !== "@revoked") unusable.push(`a key of type ${type}`);
      continue;
    }
    const blob = b64 ? Buffer.from(b64, "base64") : Buffer.alloc(0);
    if (!type || keyType(blob) !== type) {
      unusable.push("a line that cannot be read");
      continue;
    }
    entries.push({ type, blob, revoked: marker === "@revoked" });
  }
  return { entries, unusable };
}

/** The plain keys of a known_hosts text that name this server. */
export function entriesFor(text, host, port) {
  return scanKnownHosts(text, host, port).entries;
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

export class HostKeyError extends Error {
  constructor(message, { fingerprint: fp, changed = false } = {}) {
    super(message);
    this.fingerprint = fp;
    this.changed = changed;
  }
}

/** A list's text; a list that is not there is empty, one that cannot be read stops the check. */
function readList(file, what) {
  try {
    return fs.readFileSync(file, "utf8");
  } catch (err) {
    if (err && err.code === "ENOENT") return "";
    throw new HostKeyError(
      `${what} (${file}) cannot be read (${(err && err.code) || "error"}), so the extension cannot tell whether ` +
        "this server is the one on record. Nothing was sent to it. Make the file readable again, then try once more.",
    );
  }
}

/**
 * The check for one connection. `plan()` before connecting (which key types
 * to offer), `verify(blob)` when the server shows its key; `outcome` says
 * what happened, for the tool's answer.
 */
export class HostKeyCheck {
  /**
   * `acceptKey`: the fingerprint the person entered in the extension's
   * settings to accept a changed key; never a value from the chat.
   */
  constructor({ host, port, pinFile, userKnownHosts, acceptKey }) {
    this.host = host;
    this.port = port;
    this.pinFile = pinFile;
    this.userKnownHosts = userKnownHosts;
    this.acceptKey = acceptKey || "";
    this.outcome = null;
  }

  /** Throws HostKeyError when a list cannot be read or names the server in a way this check cannot use. */
  plan() {
    const pinned = scanKnownHosts(readList(this.pinFile, "The extension's list of server keys"), this.host, this.port);
    const known = { entries: [], unusable: [] };
    for (const file of this.userKnownHosts || []) {
      const one = scanKnownHosts(readList(file, "Your SSH known_hosts file"), this.host, this.port);
      known.entries.push(...one.entries);
      known.unusable.push(...one.unusable);
    }
    const good = (list) => list.entries.filter((e) => !e.revoked);
    this.source = good(pinned).length ? "pinned" : good(known).length ? "known_hosts" : "new";
    if (this.source === "new") {
      const unusable = [...new Set([...pinned.unusable, ...known.unusable])];
      if (unusable.length) {
        throw new HostKeyError(
          `this server is on record, through ${unusable.join(", ")}, which the extension cannot check. ` +
            "So it cannot tell whether the server is the one on record. Nothing was sent to it. " +
            "Install from a terminal (or the Claude app's Code tab) instead; there SSH checks the server itself.",
        );
      }
    }
    this.entries = this.source === "pinned" ? pinned.entries : known.entries;
    // A revoked key stays refused whichever list decides.
    this.revoked = [...pinned.entries, ...known.entries].filter((e) => e.revoked);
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
    if (good.length && this.acceptKey !== fp) {
      this.error = new HostKeyError(
        `the server's identity changed: it now shows the key ${fp}, not the one on record. ` +
          "That happens when a server is set up again, but also when someone sits between you and it. " +
          "Nothing was sent to it. This cannot be accepted from the chat. Only if the person set this server up " +
          "again (reinstalled or rebuilt it): they compare this fingerprint with the one their server provider's " +
          "console shows (or `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the server), enter it in the " +
          "extension's settings under 'Accept a changed server key', save, quit and reopen the Claude app, and ask " +
          "again.",
        { fingerprint: fp, changed: true },
      );
      return false;
    }
    this.pin(type, blob, { replace: good.length > 0 });
    this.outcome = {
      status: good.length ? "changed key accepted from the extension's settings" : "first connection: key remembered",
      fingerprint: fp,
    };
    return true;
  }

  pin(type, blob, { replace = false } = {}) {
    const name = hostPattern(this.host, this.port);
    const lines = readList(this.pinFile, "The extension's list of server keys")
      .split(/\r?\n/)
      .filter((line) => line.trim())
      .filter((line) => !(replace && line.split(/\s+/)[0] === name));
    lines.push(`${name} ${type} ${blob.toString("base64")}`);
    fs.mkdirSync(path.dirname(this.pinFile), { recursive: true, mode: 0o700 });
    fs.writeFileSync(this.pinFile, `${lines.join("\n")}\n`, { mode: 0o600 });
  }
}
