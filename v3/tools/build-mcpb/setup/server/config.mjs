/**
 * The extension's settings (issue #656), as Claude Desktop passes them from
 * the manifest's `user_config` into the environment. The password and the
 * key's passphrase are `sensitive` fields: Claude Desktop keeps them in the
 * operating system's secure storage, never in a chat.
 *
 * An optional field the person left empty reaches us as the literal text
 * `${user_config.<name>}` (Claude Desktop substitutes only values it has;
 * see `getMcpConfigForManifest` in the MCPB tooling), so such a value counts
 * as not set.
 *
 * The password and the passphrase are taken exactly as typed (issue #1093):
 * a space at either end, or text that happens to look like `${…}`, is part
 * of a secret. Only the exact placeholder of their own field counts as
 * empty.
 */
import os from "node:os";
import path from "node:path";

export class ConfigError extends Error {}

function value(env, name) {
  const raw = env[name];
  if (typeof raw !== "string") return "";
  const trimmed = raw.trim();
  if (/^\$\{[^}]*\}$/.test(trimmed)) return "";
  return trimmed;
}

/** A secret setting, unchanged; "" only when the field was left empty. */
function secret(env, name, field) {
  const raw = env[name];
  if (typeof raw !== "string" || raw === `\${user_config.${field}}`) return "";
  return raw;
}

/** The folder the extension keeps its list of server keys in. */
export function defaultStateDir(env = process.env) {
  const base =
    env.XDG_CONFIG_HOME ||
    (process.platform === "darwin"
      ? path.join(os.homedir(), "Library", "Application Support")
      : process.platform === "win32"
        ? env.APPDATA || path.join(os.homedir(), "AppData", "Roaming")
        : path.join(os.homedir(), ".config"));
  return path.join(base, "palaia", "setup-extension");
}

const HOST_RE = /^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$/;
const IPV6_RE = /^[0-9A-Fa-f:.]+$/;
const USER_RE = /^[A-Za-z_][A-Za-z0-9_.-]{0,31}$/;

/**
 * The settings, checked. Throws ConfigError with a sentence for the person
 * when one is missing or not usable; a password is never part of a message.
 */
export function readConfig(env = process.env) {
  let host = value(env, "PALAIA_SETUP_HOST");
  let user = value(env, "PALAIA_SETUP_USER") || "root";
  const portText = value(env, "PALAIA_SETUP_PORT") || "22";
  if (!host) throw new ConfigError("The extension has no server address yet: enter it in the extension's settings.");
  // "user@host" pasted into the address field is understood.
  const at = host.lastIndexOf("@");
  if (at > 0) {
    if (!value(env, "PALAIA_SETUP_USER") || value(env, "PALAIA_SETUP_USER") === "root") user = host.slice(0, at);
    host = host.slice(at + 1);
  }
  if (host.startsWith("[") && host.endsWith("]")) host = host.slice(1, -1);
  const isV6 = host.includes(":");
  if (isV6 ? !IPV6_RE.test(host) : !HOST_RE.test(host)) {
    throw new ConfigError("The server address in the extension's settings is not a name or IP address.");
  }
  if (!USER_RE.test(user)) throw new ConfigError("The user name in the extension's settings is not a valid login name.");
  const port = Number(portText);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new ConfigError("The SSH port in the extension's settings must be a number from 1 to 65535.");
  }
  // Set only by the person, in the extension's settings: the model in the
  // chat has no way to change them, so a changed server key is accepted only
  // by their hand.
  const acceptHostKey = value(env, "PALAIA_SETUP_ACCEPT_HOST_KEY");
  if (acceptHostKey && !/^SHA256:[A-Za-z0-9+/]{43}$/.test(acceptHostKey)) {
    throw new ConfigError(
      "'Accept a changed server key' in the extension's settings must be a fingerprint like SHA256:… exactly as the " +
        "message named it (or empty).",
    );
  }
  const stateDir = value(env, "PALAIA_SETUP_STATE_DIR") || defaultStateDir(env);
  const home = os.homedir();
  return {
    host,
    port,
    user,
    keyFile: value(env, "PALAIA_SETUP_KEY_FILE"),
    keyPassphrase: secret(env, "PALAIA_SETUP_KEY_PASSPHRASE", "key_passphrase"),
    password: secret(env, "PALAIA_SETUP_PASSWORD", "password"),
    sshDir: value(env, "PALAIA_SETUP_SSH_DIR") || path.join(home, ".ssh"),
    agent: value(env, "PALAIA_SETUP_AGENT") || value(env, "SSH_AUTH_SOCK"),
    acceptHostKey,
    stateDir,
    pinFile: path.join(stateDir, "known_hosts"),
  };
}
