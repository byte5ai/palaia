// The setup extension's command boundary (issue #656): what may reach a
// server, and that nothing else can. `node --test`.

import assert from "node:assert/strict";
import crypto from "node:crypto";
import test from "node:test";

import {
  OptionError,
  checkCommand,
  factsCommand,
  installCommand,
  isFixedCommand,
  newSetupCode,
  progressCommand,
} from "../server/commands.mjs";

test("the check is palaia's documented check line and nothing more", () => {
  assert.equal(checkCommand().text, "sh -c 'curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh'");
  assert.equal(
    checkCommand({ name: "memory", install_port: 8430 }).text,
    "sh -c 'curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh'",
  );
});

test("the installer line carries only the checked options", () => {
  assert.equal(installCommand().text, "sh -c 'curl -fsSL https://get.palaia.ai | sh'");
  assert.equal(
    installCommand({
      setup_code: "K7QM-R2XD-9FTP",
      name: "palaia",
      cloud: "off",
      install_port: 8430,
      cloud_port: 8432,
      start_fresh: true,
    }).text,
    "sh -c 'curl -fsSL https://get.palaia.ai | PALAIA_SETUP_CODE=K7QM-R2XD-9FTP PALAIA_TS_HOSTNAME=palaia " +
      "PALAIA_CLOUD=0 PALAIA_INSTALL_PORT=8430 PALAIA_CLOUD_PORT=8432 PALAIA_FRESH=1 sh'",
  );
  assert.equal(installCommand({ cloud: "on", start_fresh: false }).text, "sh -c 'curl -fsSL https://get.palaia.ai | PALAIA_CLOUD=1 sh'");
});

// Everything a conversation could try to slip into a value: quotes, command
// substitution, separators, newlines, globs, other variables.
const HOSTILE = [
  "palaia; rm -rf /",
  "palaia' ; id ; '",
  "$(id)",
  "`id`",
  "a b",
  "palaia\nid",
  "palaia&&id",
  "palaia|id",
  "*",
  "PALAIA_HARDEN=close",
  "../../etc",
  "",
  "-palaia",
  "Palaia",
];

test("a value with anything but its own characters is refused, for every option", () => {
  for (const bad of HOSTILE) {
    assert.throws(() => installCommand({ name: bad }), OptionError, `name ${JSON.stringify(bad)}`);
    assert.throws(() => installCommand({ setup_code: bad }), OptionError, `code ${JSON.stringify(bad)}`);
    assert.throws(() => installCommand({ cloud: bad }), OptionError, `cloud ${JSON.stringify(bad)}`);
    assert.throws(() => checkCommand({ name: bad }), OptionError);
  }
  for (const bad of ["8420; id", 0, 70000, 1.5, -1, "8420", null]) {
    assert.throws(() => installCommand({ install_port: bad }), OptionError);
    assert.throws(() => installCommand({ cloud_port: bad }), OptionError);
  }
  assert.throws(() => installCommand({ start_fresh: "yes" }), OptionError);
});

test("options the tools do not offer are refused, not ignored", () => {
  for (const key of ["harden", "PALAIA_HARDEN", "command", "channel", "image", "firewall", "tskey_file", "env"]) {
    assert.throws(() => installCommand({ [key]: "x" }), /unknown option/);
  }
  // The check takes no install-only option (a setup code, a fresh start).
  assert.throws(() => checkCommand({ start_fresh: true }), /unknown option/);
  assert.throws(() => checkCommand({ setup_code: "K7QM-R2XD-9FTP" }), /unknown option/);
});

test("the progress read takes only a byte offset", () => {
  const cmd = progressCommand(1234);
  assert.match(cmd.text, /tail -c \+1235 \/var\/log\/palaia-install\.log/);
  for (const bad of [-1, 1.5, "10", "1; id", Number.MAX_SAFE_INTEGER + 2, null]) {
    assert.throws(() => progressCommand(bad), OptionError, String(bad));
  }
});

test("every fixed command is one sh -c with no other single quote inside", () => {
  const all = [factsCommand(), checkCommand({ name: "x" }), installCommand({ name: "x" }), progressCommand(0)];
  for (const cmd of all) {
    assert.ok(isFixedCommand(cmd));
    assert.match(cmd.text, /^sh -c '[^']*'$/);
    assert.ok(Object.isFrozen(cmd));
  }
});

test("only commands built here count as fixed", () => {
  assert.equal(isFixedCommand("sh -c 'id'"), false);
  assert.equal(isFixedCommand({ kind: "install", text: "id" }), false);
  assert.equal(isFixedCommand(Object.freeze({ ...installCommand() })), false, "a copy is not fixed");
  assert.equal(isFixedCommand({ ...installCommand(), text: "sh -c 'id'" }), false, "nor an altered copy");
});

test("the facts command only reads", () => {
  // `command -v x` only asks whether x exists; take those out, then nothing
  // that runs, writes or installs may be left.
  const text = factsCommand().text.replace(/command -v \S+/g, "");
  for (const word of ["rm ", "mv ", "tee ", "curl -", "apt", "systemctl", "systemd-run", "palaia-install"]) {
    assert.equal(text.includes(word), false, word);
  }
  assert.equal(text.replace(/2?>\/dev\/null( 2>&1)?/g, "").includes(">"), false, "a redirection other than to /dev/null");
});

test("setup codes have the install guide's format", () => {
  for (let i = 0; i < 200; i += 1) {
    const code = newSetupCode((n) => crypto.randomBytes(n));
    assert.match(code, /^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$/);
    installCommand({ setup_code: code }); // accepted
  }
});
