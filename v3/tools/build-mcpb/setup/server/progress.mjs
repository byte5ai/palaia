/**
 * Reading what the server answered (issue #656): the facts, the installer's
 * state and its log. Pure functions, so the tests can feed them text.
 */

/** "palaia-setup: key=value" lines into an object. */
export function parseFacts(output) {
  const facts = {};
  for (const line of String(output).split(/\r?\n/)) {
    const m = /^palaia-setup: ([a-z]+)=(.*)$/.exec(line.trim());
    if (m) facts[m[1]] = m[2].trim();
  }
  return facts;
}

/** Why the installer cannot run with this login, or "" when it can. */
export function blockerFromFacts(facts) {
  if (facts.admin === "none") {
    return (
      "this login is not root and may not use sudo without typing a password, so the installer cannot run through it. " +
      "Log in as root (most providers give you root), or as a user allowed to use sudo without a password."
    );
  }
  if (facts.curl === "no") {
    return "this server has no curl, which the installer is downloaded with. Install it first (on Debian or Ubuntu: apt-get install curl).";
  }
  if (facts.system && !/^Linux\b/.test(facts.system)) {
    return `this server runs ${facts.system.split(" ")[0]}, not Linux; the installer is for Linux servers.`;
  }
  return "";
}

/**
 * Whether palaia's check (PALAIA_CHECK=1) ran to its end: "" when it did,
 * else why not, in plain words. Complete means it ended by itself with
 * status 0 and printed its closing line ("palaia check: options: …", the one
 * that names the installer's options). `curl … | sh` ends with status 0 even
 * when the download failed, since `sh` then reads nothing, so the status
 * alone does not tell.
 */
export function checkOutcome(result) {
  if (result.timedOut) return "it did not finish within two minutes.";
  if (result.code !== 0) {
    return result.code === null
      ? "the connection ended before it finished."
      : `it ended with exit status ${result.code}.`;
  }
  if (!/^palaia check: options: /m.test(String(result.output))) {
    return "it stopped before its last line, so palaia's check did not run through (often the download of https://get.palaia.ai failed).";
  }
  return "";
}

/**
 * The bytes of `buf` up to its last complete UTF-8 character, so a log read
 * cut in the middle of one continues with that whole character next time.
 */
export function completeUtf8(buf) {
  let end = buf.length;
  // Step back over at most three continuation bytes to the character's start.
  let i = end - 1;
  let back = 0;
  while (i >= 0 && back < 3 && (buf[i] & 0xc0) === 0x80) {
    i -= 1;
    back += 1;
  }
  if (i < 0) return buf.subarray(0, 0);
  const lead = buf[i];
  const need = lead >= 0xf0 ? 4 : lead >= 0xe0 ? 3 : lead >= 0xc0 ? 2 : 1;
  if (end - i < need) end = i;
  return buf.subarray(0, end);
}

const MARKS = Buffer.from("palaia-setup: marks\n");
const LOG = Buffer.from("palaia-setup: log\n");

/**
 * The progress command's answer (stdout's bytes), split into its parts.
 * `logBytes` is how far the log was read: the next read starts after it.
 */
export function parseProgress(stdout) {
  const raw = Buffer.isBuffer(stdout) ? stdout : Buffer.from(String(stdout));
  const marksAt = raw.indexOf(MARKS);
  const logAt = marksAt >= 0 ? raw.indexOf(LOG, marksAt) : -1;
  const head = (marksAt >= 0 ? raw.subarray(0, marksAt) : raw).toString("utf8");
  const facts = parseFacts(head);
  const marks = marksAt >= 0 ? raw.subarray(marksAt + MARKS.length, logAt >= 0 ? logAt : undefined).toString("utf8") : "";
  const logRaw = logAt >= 0 ? completeUtf8(raw.subarray(logAt + LOG.length)) : Buffer.alloc(0);
  const size = /^\d+$/.test(facts.size || "") ? Number(facts.size) : null;
  const status = /^\d+$/.test(facts.status || "") ? Number(facts.status) : null;
  return {
    running: facts.running === "yes",
    status,
    size,
    marks,
    log: logRaw.toString("utf8"),
    logBytes: logRaw.length,
    readable: size !== null,
  };
}

/**
 * What the install's key lines say: the setup page's address and code,
 * palaia's address once it is done, a cloud-access link to allow, errors
 * and warnings.
 */
export function summarize(marks) {
  const out = { setupPage: null, code: null, address: null, cloudLink: null, errors: [], warnings: [] };
  for (const raw of String(marks).split(/\r?\n/)) {
    const line = raw.replace(/\s+$/, "");
    let m;
    if ((m = /^\s+Open\s+(\S+)/.exec(line))) out.setupPage = m[1];
    else if ((m = /^\s+Code\s+(\S+)/.exec(line))) out.code = m[1];
    else if ((m = /palaia: done \S*\s+Open (\S+)/.exec(line))) out.address = m[1];
    else if (/palaia: ERROR:/.test(line)) out.errors.push(line.replace(/^.*?palaia: ERROR:\s*/, ""));
    else if (/palaia: WARNING/.test(line)) out.warnings.push(line.replace(/^.*?palaia: /, ""));
    else if ((m = /(https:\/\/login\.tailscale\.com\/\S+)/.exec(line))) out.cloudLink = m[1];
  }
  return out;
}

/**
 * One word for where the install stands, and what to tell the person next.
 */
export function stateOf({ running, status, summary }) {
  if (running) {
    if (summary.setupPage && !summary.address) {
      return {
        state: "waiting_for_setup_page",
        next:
          "Tell the person to open the setup page address in their browser, type the setup code and click " +
          "'Connect with Tailscale' (they need a free Tailscale account and the Tailscale app on this device). " +
          "The page waits up to 30 minutes. Then call install_progress again until the install is done.",
      };
    }
    return { state: "running", next: "The install is still running. Call install_progress again in a moment." };
  }
  if (status === 0 || summary.address) {
    return {
      state: "done",
      next:
        "palaia runs. The person opens palaia's address (Tailscale app on) and follows palaia's own setup there. " +
        "Say 'palaia is running', not 'done', until an AI app is connected.",
    };
  }
  if (status !== null) {
    return {
      state: "failed",
      next:
        "The install stopped with an error (see errors and the log). Explain it in plain words; running start_install " +
        "again is safe and keeps palaia's data.",
    };
  }
  return { state: "not_started", next: "No install has run on this server yet (or it was restarted). Use start_install." };
}
