/**
 * The only commands the setup extension ever runs on a server (issue #656).
 *
 * This file is the extension's security boundary. The extension logs in with
 * credentials that can usually become root, so it must never run anything a
 * conversation could make up. Every command it sends is built here, from a
 * fixed text and option values that are checked against a strict pattern
 * first. There is no way to pass a command in: `remote.mjs` runs only objects
 * this module made (`isFixedCommand`), never a string.
 *
 * The commands, all wrapped in `sh -c '…'` so they read the same under any
 * login shell:
 *
 *   facts      what the server is: system, distribution, whether this login
 *              is root or may use sudo without a password, whether curl and
 *              systemd are there. Reads only.
 *   check      palaia's own check: `curl -fsSL https://get.palaia.ai |
 *              PALAIA_CHECK=1 sh`. It only looks and changes nothing.
 *   install    palaia's installer: `curl -fsSL https://get.palaia.ai | sh`,
 *              with the checked options. It installs palaia, or updates it
 *              when it is there already.
 *   progress   reads the installer's state, its key lines and its log from a
 *              byte offset. Reads only.
 *
 * The option values reach the server only as `NAME=value` words made of
 * letters, digits and dashes, so no value can carry a quote, a space or any
 * other shell syntax.
 */

// Every command this module built, and only those: a copy or a look-alike
// object is not in here, whatever it holds.
const BUILT = new WeakSet();

/** The installer, as the docs and the install guide name it. */
export const INSTALLER_URL = "https://get.palaia.ai";

/** Where the installer keeps its log, state and status (get-palaia.sh). */
export const INSTALL_LOG = "/var/log/palaia-install.log";
const INSTALL_PID = "/run/palaia-install.pid";
const INSTALL_STATUS = "/run/palaia-install.status";

/** How much of the log one progress read returns at most. */
export const LOG_CHUNK_BYTES = 48 * 1024;

/** Characters of a setup code: capital letters and digits without 0, O, 1, I. */
const CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

export class OptionError extends Error {}

function fixed(kind, text, extra = {}) {
  const command = Object.freeze({ kind, text, ...extra });
  BUILT.add(command);
  return command;
}

/** True only for a command this module built. */
export function isFixedCommand(value) {
  return Boolean(value && typeof value === "object" && BUILT.has(value));
}

/** A new setup code, e.g. K7QM-R2XD-9FTP (the install guide's format). */
export function newSetupCode(randomBytes) {
  const bytes = randomBytes(12);
  let code = "";
  for (let i = 0; i < 12; i += 1) {
    if (i > 0 && i % 4 === 0) code += "-";
    code += CODE_ALPHABET[bytes[i] % CODE_ALPHABET.length];
  }
  return code;
}

const PATTERNS = {
  setup_code: /^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$/,
  name: /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/,
};

function checkPort(field, value) {
  if (!Number.isInteger(value) || value < 1 || value > 65535) {
    throw new OptionError(`${field} must be a whole number from 1 to 65535.`);
  }
  return String(value);
}

function checkPattern(field, value, hint) {
  if (typeof value !== "string" || !PATTERNS[field].test(value)) {
    throw new OptionError(`${field} ${hint}`);
  }
  return value;
}

/**
 * The installer's options from a tool call's arguments, as NAME=value words.
 * Unknown arguments are refused rather than ignored, so a misspelt option
 * never silently installs something else.
 */
export function installerOptions(args, { allowed }) {
  const words = [];
  for (const key of Object.keys(args)) {
    if (!allowed.includes(key)) throw new OptionError(`unknown option: ${key}`);
  }
  if (args.setup_code !== undefined) {
    const code = checkPattern(
      "setup_code",
      args.setup_code,
      "must look like K7QM-R2XD-9FTP: three groups of four capital letters and digits, without 0, O, 1 or I.",
    );
    words.push(`PALAIA_SETUP_CODE=${code}`);
  }
  if (args.name !== undefined) {
    const name = checkPattern(
      "name",
      args.name,
      "may hold only lowercase letters, digits and dashes (not first or last), at most 63.",
    );
    words.push(`PALAIA_TS_HOSTNAME=${name}`);
  }
  if (args.cloud !== undefined) {
    if (args.cloud !== "on" && args.cloud !== "off") {
      throw new OptionError('cloud must be "on" or "off".');
    }
    words.push(`PALAIA_CLOUD=${args.cloud === "on" ? "1" : "0"}`);
  }
  if (args.install_port !== undefined) {
    words.push(`PALAIA_INSTALL_PORT=${checkPort("install_port", args.install_port)}`);
  }
  if (args.cloud_port !== undefined) {
    words.push(`PALAIA_CLOUD_PORT=${checkPort("cloud_port", args.cloud_port)}`);
  }
  if (args.start_fresh !== undefined) {
    if (typeof args.start_fresh !== "boolean") throw new OptionError("start_fresh must be true or false.");
    if (args.start_fresh) words.push("PALAIA_FRESH=1");
  }
  // Defence in depth: whatever the checks above let through, a word that is
  // not NAME=[A-Za-z0-9-] never reaches a command line.
  for (const word of words) {
    if (!/^PALAIA_[A-Z_]+=[A-Za-z0-9-]+$/.test(word)) throw new OptionError(`refused option ${word}`);
  }
  return words;
}

export const CHECK_OPTIONS = ["name", "install_port", "cloud_port"];
export const INSTALL_OPTIONS = ["setup_code", "name", "cloud", "install_port", "cloud_port", "start_fresh"];

function wrap(script) {
  if (script.includes("'")) throw new Error("a fixed command may not contain a single quote");
  return `sh -c '${script}'`;
}

/** What the server is. Reads only. */
export function factsCommand() {
  return fixed(
    "facts",
    wrap(
      [
        'echo "palaia-setup: system=$(uname -sm)"',
        '( . /etc/os-release 2>/dev/null; echo "palaia-setup: distribution=${PRETTY_NAME:-unknown}" )',
        'if [ "$(id -u)" = 0 ]; then echo "palaia-setup: admin=root";' +
          ' elif sudo -n true 2>/dev/null; then echo "palaia-setup: admin=sudo";' +
          ' else echo "palaia-setup: admin=none"; fi',
        'if command -v curl >/dev/null 2>&1; then echo "palaia-setup: curl=yes"; else echo "palaia-setup: curl=no"; fi',
        'if command -v systemd-run >/dev/null 2>&1; then echo "palaia-setup: systemd=yes"; else echo "palaia-setup: systemd=no"; fi',
      ].join("; "),
    ),
  );
}

/** palaia's check (PALAIA_CHECK=1): only looks, changes nothing. */
export function checkCommand(args = {}) {
  const words = installerOptions(args, { allowed: CHECK_OPTIONS });
  return fixed("check", wrap(`curl -fsSL ${INSTALLER_URL} | ${["PALAIA_CHECK=1", ...words].join(" ")} sh`));
}

/** palaia's installer: installs palaia, or updates it. */
export function installCommand(args = {}) {
  const words = installerOptions(args, { allowed: INSTALL_OPTIONS });
  const env = words.length ? `${words.join(" ")} ` : "";
  return fixed("install", wrap(`curl -fsSL ${INSTALLER_URL} | ${env}sh`));
}

/**
 * The installer's state and its log from byte `offset` on. Reads only; as
 * root, or through `sudo -n` (the log is root's alone).
 */
export function progressCommand(offset = 0) {
  if (!Number.isSafeInteger(offset) || offset < 0) throw new OptionError("from must be a byte offset of 0 or more.");
  const script = [
    'S=""',
    '[ "$(id -u)" = 0 ] || S="sudo -n"',
    `held="$(cat ${INSTALL_PID} 2>/dev/null)" || held=""`,
    "running=no",
    'case "$held" in "starting "*) running=yes ;; ""|*[!0-9]*) ;;' +
      ` *) tr "\\0" " " </proc/"$held"/cmdline 2>/dev/null | grep -q " palaia-install " && running=yes ;; esac`,
    'echo "palaia-setup: running=$running"',
    `echo "palaia-setup: status=$(cat ${INSTALL_STATUS} 2>/dev/null)"`,
    `size="$($S stat -c %s ${INSTALL_LOG} 2>/dev/null)" || size=""`,
    'echo "palaia-setup: size=$size"',
    'echo "palaia-setup: marks"',
    `$S grep -E "^ +(Open|Code) |palaia: (done|ERROR|WARNING)|Tailscale asks|login\\.tailscale\\.com" ${INSTALL_LOG} 2>/dev/null | tail -n 40`,
    'echo "palaia-setup: log"',
    `$S tail -c +${offset + 1} ${INSTALL_LOG} 2>/dev/null | head -c ${LOG_CHUNK_BYTES}`,
  ].join("; ");
  return fixed("progress", wrap(script), { offset });
}
