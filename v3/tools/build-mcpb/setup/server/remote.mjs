/**
 * The SSH connection of the setup extension (issue #656), through the `ssh2`
 * library bundled with it: Claude Desktop ships Node but no SSH client the
 * extension could rely on, and `ssh2` lets it hold the password in memory
 * instead of handing it to another program.
 *
 * What a connection may do is narrow on purpose:
 *
 *   - It runs only commands `commands.mjs` built (`isFixedCommand`); a plain
 *     string is refused before anything is sent.
 *   - It asks for no terminal, no shell, no forwarding and no environment:
 *     one `exec` request per command, nothing else.
 *   - It checks the server's key before it logs in (`hostkeys.mjs`).
 *
 * Logging in prefers keys: the key file named in the settings, else the
 * person's SSH agent and their usual key files (`~/.ssh/id_ed25519`,
 * `id_ecdsa`, `id_rsa`), and the password from the settings only after
 * those. The password and the passphrase never appear in a message.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import ssh2 from "ssh2";

import { isFixedCommand } from "./commands.mjs";
import { HostKeyCheck, HostKeyError } from "./hostkeys.mjs";

const { Client, utils } = ssh2;

export class LoginError extends Error {}

const DEFAULT_KEYS = ["id_ed25519", "id_ecdsa", "id_rsa"];

/** The person's SSH agent, if one can be found from here. */
export function findAgent(config, { platform = process.platform, run = execFileSync } = {}) {
  if (config.agent) return config.agent;
  if (platform === "darwin") {
    // Apps started from the Dock get the agent from launchd, which Claude
    // Desktop may not pass on to an extension.
    try {
      const sock = String(run("launchctl", ["getenv", "SSH_AUTH_SOCK"], { timeout: 3000 })).trim();
      if (sock) return sock;
    } catch {
      // no agent
    }
  }
  if (platform === "win32") {
    const pipe = "\\\\.\\pipe\\openssh-ssh-agent";
    if (fs.existsSync(pipe)) return pipe;
  }
  return "";
}

/**
 * What a keyboard-interactive prompt must say to get the password: "password"
 * in one of the languages SSH servers and PAM ask in. Matched as whole words,
 * on the text in lower case and, for Latin letters, without accents.
 */
const PASSWORD_WORDS =
  /(?<![\p{L}\p{N}])(?:password|passwd|passwort|kennwort|mot de passe|contrasena|senha|palavra-passe|wachtwoord|losenord|adgangskode|passord|salasana|hasło|haslo|heslo|parola|jelszo|sifre|пароль)(?![\p{L}\p{N}])|パスワード|密码|密碼|비밀번호/u;

/**
 * Words that make a prompt something other than the password the settings
 * hold, even when it says "password": a one-time code or token (a "one-time
 * password" too), a second factor, or a new password to set or repeat.
 */
const NOT_THE_PASSWORD =
  /(?<![\p{L}\p{N}])(?:one[- ]?time|otp|totp|hotp|oath|codes?|codigo|codice|kod|token|passcode|pin|tan|verif\p{L}*|2fa|mfa|two[- ]?factor|second factor|authenticator|duo|yubikey|einmal\p{L}*|new|neu\p{L}*|nouve\p{L}*|nuev\p{L}*|nuov\p{L}*|again|retype|re-?enter|repeat|confirm\p{L}*)(?![\p{L}\p{N}])/u;

/** `user@host`, the host by name, IPv4 or bracketed IPv6 address. */
const USER_AT_HOST = /[\p{L}\p{N}._-]+@(?:\[[0-9a-f:.%]+\]|[\p{L}\p{N}._-]+)/gu;

/** Words that introduce the account a prompt is about: "Password for tester:". */
const FOR_ACCOUNT =
  "(?:for|für|fuer|pour|para|per|voor|för|til|dla|pro)\\s+(?:(?:user|login|account|benutzer|utilisateur|usuario|utente)\\s+)?";

/**
 * `lower` without the login's own `name` (a user or server name), taken out
 * only where it can be nothing but that name: in front of `'s`, at the end
 * of "for <name>", and, for a server name or address with a dot or colon,
 * wherever it stands on its own. Everything else stays as the server wrote
 * it: a user called `new`, `pin` or `pass` changes no word of the prompt.
 */
function withoutName(lower, name) {
  const word = String(name || "").toLowerCase();
  if (!word) return lower;
  const literal = word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const alone = `(?<![\\p{L}\\p{N}._-])${literal}(?![\\p{L}\\p{N}_-]|\\.[\\p{L}\\p{N}])`;
  let text = lower
    .replace(new RegExp(`${alone}(?=['’]s(?![\\p{L}\\p{N}]))`, "gu"), " ")
    .replace(
      new RegExp(
        `(?<![\\p{L}\\p{N}])(${FOR_ACCOUNT}["'\`‘’“„«]?)${alone}(?=["'´\`‘’”“»]?\\s*(?:[:.,)\\]]|$|(?:on|at|auf|sur|en|su)\\s))`,
        "gu",
      ),
      "$1 ",
    );
  if (/[.:]/.test(word)) text = text.replace(new RegExp(alone, "gu"), " ");
  return text;
}

/**
 * The text in lower case, and the same without accents (é -> e). Any
 * `user@host` and the login's own user and server names, where they stand
 * as names (`withoutName`), are left out first: they are no words of the
 * prompt (a server named `code.example.com` still asks for the password with
 * "tester@code.example.com's password:").
 */
function forms(text, names = []) {
  let lower = String(text || "").toLowerCase().replace(USER_AT_HOST, " ");
  for (const name of names) lower = withoutName(lower, name);
  return [lower, lower.normalize("NFKD").replace(/\p{M}/gu, "")];
}

/**
 * Whether one keyboard-interactive round is a plain ask for the password:
 * one hidden prompt that names the password, and nothing in the round (its
 * name, instructions or prompt) that names a one-time code, a second factor
 * or a new password (issue #1181). `names`: the login's user and server
 * names, which are no words of the prompt.
 */
export function isPasswordRound(name, instructions, prompts, names = []) {
  const list = Array.isArray(prompts) ? prompts : [];
  if (list.length !== 1 || !list[0] || list[0].echo !== false) return false;
  const prompt = forms(list[0].prompt, names);
  if (!prompt.some((text) => PASSWORD_WORDS.test(text))) return false;
  const round = [...forms(name, names), ...forms(instructions, names), ...prompt];
  return !round.some((text) => NOT_THE_PASSWORD.test(text));
}

/**
 * The keyboard-interactive answer: the password, once, for a round that is
 * plainly an ask for it (`isPasswordRound`). A server that asks anything
 * else (several prompts at once, a visible prompt, a prompt that does not
 * name the password or names a one-time code, or a second round after the
 * password) gets no answer: `onStop` is called and the login stops there, so
 * the password never goes into a field meant for something else. `names`:
 * the login's user and server names (see `isPasswordRound`).
 */
export function passwordPrompter(password, onStop, names = []) {
  let answered = false;
  return (name, instructions, _lang, prompts, finish) => {
    if (!answered && isPasswordRound(name, instructions, prompts, names)) {
      answered = true;
      return finish([password]);
    }
    return onStop();
  };
}

/**
 * The ways to log in, in order, with a note for each key that could not be
 * used (an encrypted key without its passphrase, say). `onChallenge` is
 * called when the server asks more than the password (see
 * `passwordPrompter`).
 */
export function loginMethods(config, { agent = "", onChallenge = () => {} } = {}) {
  const methods = [];
  const notes = [];
  const user = config.user;
  const addKey = (file, { named }) => {
    let text;
    try {
      text = fs.readFileSync(file);
    } catch {
      if (named) notes.push(`the key file in the settings (${file}) could not be read.`);
      return;
    }
    const parsed = utils.parseKey(text, config.keyPassphrase || undefined);
    if (parsed instanceof Error) {
      const encrypted = /encrypted|passphrase/i.test(parsed.message);
      notes.push(
        encrypted
          ? `the key ${path.basename(file)} is protected by a passphrase; enter it in the extension's settings to use it.`
          : `the key ${path.basename(file)} could not be read as an SSH key.`,
      );
      return;
    }
    methods.push({ label: `key ${path.basename(file)}`, auth: { type: "publickey", username: user, key: text, passphrase: config.keyPassphrase || undefined } });
  };
  if (config.keyFile) {
    addKey(config.keyFile, { named: true });
  } else {
    if (agent) methods.push({ label: "SSH agent", auth: { type: "agent", username: user, agent } });
    for (const name of DEFAULT_KEYS) {
      const file = path.join(config.sshDir, name);
      if (fs.existsSync(file)) addKey(file, { named: false });
    }
  }
  if (config.password) {
    methods.push({ label: "password", auth: { type: "password", username: user, password: config.password } });
    methods.push({
      label: "password",
      auth: {
        type: "keyboard-interactive",
        username: user,
        prompt: passwordPrompter(config.password, onChallenge, [user, config.host]),
      },
    });
  }
  return { methods, notes };
}

/**
 * One logged-in connection. `connect()` resolves with it; `run(command)`
 * runs one fixed command; `close()` ends it.
 */
export class Connection {
  constructor(config, { readyTimeoutMs = 20000 } = {}) {
    this.config = config;
    this.readyTimeoutMs = readyTimeoutMs;
    this.client = new Client();
    this.loginUsed = "";
    this.hostKey = null;
  }

  connect() {
    const { config } = this;
    const agent = findAgent(config);
    let challenged = null;
    const { methods, notes } = loginMethods(config, {
      agent,
      onChallenge: () => {
        challenged = new LoginError(
          "the server asks for more than the password at login (for example a one-time code), which the " +
            "extension cannot answer. Nothing more was sent. Install from a terminal (or the Claude app's Code tab) " +
            "instead, where you can answer the server yourself.",
        );
        this.client.end();
      },
    });
    this.notes = notes;
    if (!methods.length) {
      return Promise.reject(
        new LoginError(
          "there is no way to log in yet: no SSH key was found on this computer and the extension's settings hold no password. " +
            "Enter the server password (or pick your key file) in the extension's settings.",
        ),
      );
    }
    const check = new HostKeyCheck({
      host: config.host,
      port: config.port,
      pinFile: config.pinFile,
      userKnownHosts: [path.join(config.sshDir, "known_hosts")],
      acceptKey: config.acceptHostKey,
    });
    let serverHostKey;
    try {
      ({ serverHostKey } = check.plan());
    } catch (err) {
      return Promise.reject(err);
    }
    let index = 0;
    const tried = [];
    return new Promise((resolve, reject) => {
      let settled = false;
      const fail = (err) => {
        if (settled) return;
        settled = true;
        this.client.end();
        reject(err);
      };
      this.client.on("ready", () => {
        if (settled) return;
        settled = true;
        this.hostKey = check.outcome;
        resolve(this);
      });
      this.client.on("error", (err) => {
        if (check.error) return fail(check.error);
        if (challenged) return fail(challenged);
        // An agent that cannot be reached is skipped; ssh2 goes on with the
        // next way to log in by itself.
        if (err.level === "agent") return undefined;
        if (err.level === "client-authentication") {
          return fail(
            new LoginError(
              `the server did not accept the login as ${config.user} (tried: ${[...new Set(tried)].join(", ") || "nothing"}). ` +
                "Check the user name, the password or the key in the extension's settings." +
                (notes.length ? ` Also: ${notes.join(" ")}` : ""),
            ),
          );
        }
        if (err.level === "client-timeout") {
          return fail(new LoginError(`the server at ${config.host} did not answer in time.`));
        }
        const code = err.code ? ` (${err.code})` : "";
        return fail(new LoginError(`could not connect to ${config.host} port ${config.port}${code}: ${err.message}`));
      });
      this.client.on("close", () =>
        fail(check.error || challenged || new LoginError(`the connection to ${config.host} closed.`)),
      );
      this.client.connect({
        host: config.host,
        port: config.port,
        username: config.user,
        readyTimeout: this.readyTimeoutMs,
        keepaliveInterval: 10000,
        algorithms: serverHostKey ? { serverHostKey } : undefined,
        hostVerifier: (key) => check.verify(key),
        authHandler: (_methodsLeft, _partial, next) => {
          if (index >= methods.length) return next(false);
          const method = methods[index];
          index += 1;
          tried.push(method.label);
          this.loginUsed = method.label;
          return next(method.auth);
        },
      });
    });
  }

  /**
   * Runs one fixed command. Resolves { output, stdout, code } once it ends,
   * or as soon as `until(outputSoFar)` is true (the channel is closed then),
   * or when `timeoutMs` passes ({ timedOut: true }). `output` is stdout and
   * stderr as text, in the order they came; `stdout` is stdout's bytes.
   *
   * The time counts from the request on, not from the server's confirmation:
   * a server that keeps the connection but never confirms the command fails
   * the call when the time is up, and the connection is closed (it is of no
   * use any more).
   */
  run(command, { timeoutMs = 60000, until = null } = {}) {
    if (!isFixedCommand(command)) {
      return Promise.reject(new Error("refused: the setup extension runs only its own fixed commands."));
    }
    return new Promise((resolve, reject) => {
      let stream = null;
      let done = false;
      const all = [];
      const out = [];
      const text = () => Buffer.concat(all).toString("utf8");
      const finish = (result) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve({ output: text(), stdout: Buffer.concat(out), ...result });
      };
      const timer = setTimeout(() => {
        if (stream) {
          finish({ timedOut: true, code: null });
          stream.close();
          return;
        }
        done = true;
        this.client.end();
        reject(
          new LoginError(
            `the server at ${this.config.host} did not take the command within ${Math.round(timeoutMs / 1000)} seconds; ` +
              "the connection was closed. Try again in a moment.",
          ),
        );
      }, timeoutMs);
      this.client.exec(command.text, (err, channel) => {
        if (done) {
          // Too late: the call already failed. Close what the server opened after all.
          if (channel) channel.close();
          return undefined;
        }
        if (err) {
          done = true;
          clearTimeout(timer);
          return reject(err);
        }
        stream = channel;
        const onData = (isStdout) => (chunk) => {
          all.push(chunk);
          if (isStdout) out.push(chunk);
          if (until && until(text())) {
            finish({ code: null, stopped: true });
            stream.close();
          }
        };
        stream.on("data", onData(true));
        stream.stderr.on("data", onData(false));
        stream.on("close", (code) => finish({ code: typeof code === "number" ? code : null }));
        return undefined;
      });
    });
  }

  close() {
    this.client.end();
  }
}

export { HostKeyError };
