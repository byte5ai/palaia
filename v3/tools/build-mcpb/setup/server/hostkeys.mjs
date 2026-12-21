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
 * the new key's fingerprint, and that change is noted in the state folder
 * (`key-changes.json`: server, port, the keys on record, the new key). Only
 * when the person enters that exact fingerprint in the extension's settings
 * (`accept_host_key`, a field the model in the chat cannot set) does the new
 * key replace the old one, in the extension's list only, and only for the
 * change noted: the same server and port, the same keys on record. The note
 * is used up then, so a fingerprint left in the settings never accepts a
 * later change, or another server.
 *
 * The extension's list is changed under a lock (`known_hosts.lock`, shared
 * by every copy of the extension on this computer), after reading it again,
 * and replaced as a whole (a new file, then a rename), never rewritten in
 * place. Two first connections at the same time therefore cannot both
 * remember a key: the second sees the first's key and is checked against it.
 *
 * A list that names the server in a way this check cannot use (a
 * certificate authority, a key type it does not offer, a broken line) or
 * that cannot be read stops the connection before anything is sent: the
 * server is not new, so accepting its key as new would skip the person's
 * own trust decision. The same holds for a list that is a link to a file
 * that is not there: that is no empty list.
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

/**
 * For a path that is not there: the link on its way that points nowhere
 * (the file itself, or a folder above it), or "" when there is none and the
 * file is simply missing.
 */
export function brokenLink(file) {
  let p = path.resolve(file);
  for (;;) {
    let st;
    try {
      st = fs.lstatSync(p);
    } catch {
      const up = path.dirname(p);
      if (up === p) return "";
      p = up;
      continue;
    }
    if (!st.isSymbolicLink()) return "";
    try {
      fs.statSync(p);
      return "";
    } catch {
      return p;
    }
  }
}

/** A list's text; a list that is not there is empty, one that cannot be read stops the check. */
function readList(file, what) {
  try {
    return fs.readFileSync(file, "utf8");
  } catch (err) {
    if (err && err.code === "ENOENT") {
      const link = brokenLink(file);
      if (!link) return "";
      throw new HostKeyError(
        `${what} (${file}) cannot be read: ${link === path.resolve(file) ? "it is" : `${link} is`} a link to ` +
          "something that is not there. So the extension cannot tell whether this server is the one on record. " +
          "Nothing was sent to it. Fix or remove that link, then try once more.",
      );
    }
    throw new HostKeyError(
      `${what} (${file}) cannot be read (${(err && err.code) || "error"}), so the extension cannot tell whether ` +
        "this server is the one on record. Nothing was sent to it. Make the file readable again, then try once more.",
    );
  }
}

/** Writes `text` to `file` as a whole: a new file next to it, then a rename over it. */
function replaceFile(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  const temp = `${file}.${process.pid}.${crypto.randomBytes(6).toString("hex")}.new`;
  const fd = fs.openSync(temp, "wx", 0o600);
  try {
    fs.writeSync(fd, text);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  try {
    fs.renameSync(temp, file);
  } catch (err) {
    fs.rmSync(temp, { force: true });
    throw err;
  }
}

/** Waits `ms` without giving up the thread (the check runs inside ssh2's synchronous key callback). */
function pause(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

/** A lasting problem with the lock file: waiting would not end it. */
function lockFileError(lockFile, what, err) {
  const code = err && err.code ? ` (${err.code})` : "";
  return new HostKeyError(
    `the lock of the extension's list of server keys (${lockFile}) ${what}${code}. Nothing was sent to the ` +
      "server. Remove that file, then try again.",
  );
}

/**
 * Runs `work` while holding `lockFile`, a file only one process can create.
 * A lock older than `staleMs` was left by a process that died while holding
 * it, and is taken over. Gives up with a HostKeyError after `waitMs`, and at
 * once when the lock path cannot be used at all: something other than a
 * file in its place (a link, even one that points nowhere, or a folder), or
 * a stale lock that cannot be read or removed (issue #1182). Every way
 * round the loop checks the time, so it never spins.
 */
export function withLock(lockFile, work, { waitMs = 10000, staleMs = 30000 } = {}) {
  fs.mkdirSync(path.dirname(lockFile), { recursive: true, mode: 0o700 });
  const until = Date.now() + waitMs;
  let fd;
  for (;;) {
    try {
      fd = fs.openSync(lockFile, "wx", 0o600);
      break;
    } catch (err) {
      if (!err || err.code !== "EEXIST") throw err;
    }
    // lstat, not stat: a link at the lock path makes the exclusive open fail
    // while stat, following it, finds nothing.
    let held = null;
    try {
      held = fs.lstatSync(lockFile);
    } catch (err) {
      if (!err || err.code !== "ENOENT") throw lockFileError(lockFile, "could not be read", err);
      // released meanwhile: try again at once
    }
    if (held && !held.isFile()) {
      throw lockFileError(lockFile, "is not a lock file of the extension but a link or a folder", null);
    }
    let retryNow = !held;
    if (held && Date.now() - held.mtimeMs > staleMs) {
      try {
        fs.unlinkSync(lockFile);
      } catch (err) {
        if (!err || err.code !== "ENOENT") {
          throw lockFileError(lockFile, "is left over from a connection that ended and could not be removed", err);
        }
      }
      retryNow = true;
    }
    if (Date.now() >= until) {
      throw new HostKeyError(
        `another connection of the extension is updating its list of server keys (${lockFile}). Nothing was sent ` +
          "to the server. Try again in a moment.",
      );
    }
    if (!retryNow) pause(50);
  }
  try {
    fs.writeSync(fd, String(process.pid));
    return work();
  } finally {
    fs.closeSync(fd);
    fs.rmSync(lockFile, { force: true });
  }
}

/** The fingerprints of a list of entries, sorted: what a noted change compares. */
function fingerprints(entries) {
  return [...new Set(entries.map((e) => fingerprint(e.blob)))].sort();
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

  /** False (the reason in `this.error`) to stop the connection, else true. */
  verify(blob) {
    try {
      return this.decide(blob);
    } catch (err) {
      this.error =
        err instanceof HostKeyError
          ? err
          : new HostKeyError(
              `the extension could not update its list of server keys (${this.pinFile}): ${err.message}. ` +
                "Nothing was sent to the server.",
            );
      return false;
    }
  }

  decide(blob) {
    const fp = fingerprint(blob);
    if (this.revoked.some((e) => e.blob.equals(blob))) {
      throw new HostKeyError(`the server showed a key that is marked as revoked (${fp}).`, { fingerprint: fp });
    }
    const good = this.entries.filter((e) => !e.revoked);
    if (this.source === "pinned" && good.some((e) => e.blob.equals(blob))) {
      this.outcome = { status: "known", fingerprint: fp };
      return true;
    }
    // Anything else writes to the extension's list, or may: decide again under
    // its lock, from the list as it is now (another connection may just have
    // written to it).
    return withLock(`${this.pinFile}.lock`, () => this.decideLocked(blob, fp));
  }

  decideLocked(blob, fp) {
    const type = keyType(blob);
    const name = hostPattern(this.host, this.port);
    const pinned = scanKnownHosts(readList(this.pinFile, "The extension's list of server keys"), this.host, this.port);
    if (pinned.entries.some((e) => e.revoked && e.blob.equals(blob))) {
      throw new HostKeyError(`the server showed a key that is marked as revoked (${fp}).`, { fingerprint: fp });
    }
    const pinnedGood = pinned.entries.filter((e) => !e.revoked);
    let onRecord;
    let source;
    if (pinnedGood.length) {
      onRecord = pinnedGood;
      source = "pinned";
    } else if (this.source === "known_hosts") {
      onRecord = this.entries.filter((e) => !e.revoked);
      source = "known_hosts";
    } else {
      onRecord = [];
      source = "new";
    }
    if (onRecord.some((e) => e.blob.equals(blob))) {
      if (source === "known_hosts") this.writePins([...this.pinLines(name, false), `${name} ${type} ${blob.toString("base64")}`]);
      this.outcome = { status: source === "known_hosts" ? "known from your SSH settings" : "known", fingerprint: fp };
      return true;
    }
    if (!onRecord.length) {
      this.writePins([...this.pinLines(name, false), `${name} ${type} ${blob.toString("base64")}`]);
      this.outcome = { status: "first connection: key remembered", fingerprint: fp };
      return true;
    }
    // Another key than the one on record.
    const change = { old: fingerprints(onRecord), new: fp };
    const changes = this.readChanges();
    const noted = changes[name];
    const matches =
      noted &&
      noted.new === fp &&
      Array.isArray(noted.old) &&
      noted.old.length === change.old.length &&
      noted.old.every((v, i) => v === change.old[i]);
    if (this.acceptKey === fp && matches) {
      this.writePins([...this.pinLines(name, true), `${name} ${type} ${blob.toString("base64")}`]);
      delete changes[name];
      this.writeChanges(changes);
      this.outcome = { status: "changed key accepted from the extension's settings", fingerprint: fp };
      return true;
    }
    if (this.acceptKey === fp) {
      // The right fingerprint, but no change this extension reported for this
      // server, port and old key: one used before, or meant for another.
      throw new HostKeyError(
        `the server shows the key ${fp}, and that fingerprint is in the extension's settings under 'Accept a ` +
          "changed server key', but it does not belong to a change the extension reported for this server (it was " +
          "already used once, or it was meant for another server or an earlier key). Nothing was sent to it. " +
          "The person empties that field, saves, quits and reopens the Claude app and asks again; the extension " +
          "then reports the change anew.",
        { fingerprint: fp, changed: true },
      );
    }
    changes[name] = change;
    this.writeChanges(changes);
    throw new HostKeyError(
      `the server's identity changed: it now shows the key ${fp}, not the one on record. ` +
        "That happens when a server is set up again, but also when someone sits between you and it. " +
        "Nothing was sent to it. This cannot be accepted from the chat. Only if the person set this server up " +
        "again (reinstalled or rebuilt it): they compare this fingerprint with the one their server provider's " +
        "console shows (or `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the server), enter it in the " +
        "extension's settings under 'Accept a changed server key', save, quit and reopen the Claude app, and ask " +
        "again. That accepts this one change once.",
      { fingerprint: fp, changed: true },
    );
  }

  /** The list's lines, without this server's when `dropThisServer`. */
  pinLines(name, dropThisServer) {
    return readList(this.pinFile, "The extension's list of server keys")
      .split(/\r?\n/)
      .filter((line) => line.trim())
      .filter((line) => !(dropThisServer && line.split(/\s+/)[0] === name));
  }

  writePins(lines) {
    replaceFile(this.pinFile, `${lines.join("\n")}\n`);
  }

  get changesFile() {
    return path.join(path.dirname(this.pinFile), "key-changes.json");
  }

  /** The changes reported and not accepted yet; a file that is unreadable counts as none noted. */
  readChanges() {
    try {
      const data = JSON.parse(fs.readFileSync(this.changesFile, "utf8"));
      return data && typeof data === "object" && !Array.isArray(data) ? data : {};
    } catch {
      return {};
    }
  }

  writeChanges(changes) {
    replaceFile(this.changesFile, `${JSON.stringify(changes, null, 2)}\n`);
  }
}
