// The extension's settings as Claude Desktop passes them (issue #656).

import assert from "node:assert/strict";
import test from "node:test";

import { ConfigError, readConfig } from "../server/config.mjs";

const EMPTY = {
  PALAIA_SETUP_USER: "${user_config.user}",
  PALAIA_SETUP_PORT: "${user_config.port}",
  PALAIA_SETUP_KEY_FILE: "${user_config.key_file}",
  PALAIA_SETUP_KEY_PASSPHRASE: "${user_config.key_passphrase}",
  PALAIA_SETUP_PASSWORD: "${user_config.password}",
  PALAIA_SETUP_ACCEPT_HOST_KEY: "${user_config.accept_host_key}",
};

test("a field left empty arrives as its placeholder and counts as not set", () => {
  const config = readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "203.0.113.7" });
  assert.equal(config.user, "root");
  assert.equal(config.port, 22);
  assert.equal(config.keyFile, "");
  assert.equal(config.password, "");
  assert.equal(config.keyPassphrase, "");
});

test("a pasted user@address is understood", () => {
  const config = readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "ubuntu@server.example.com", PALAIA_SETUP_USER: "root" });
  assert.equal(config.user, "ubuntu");
  assert.equal(config.host, "server.example.com");
  assert.equal(readConfig({ PALAIA_SETUP_HOST: "[2001:db8::1]" }).host, "2001:db8::1");
});

test("a missing or unusable address, user or port is a plain message", () => {
  assert.throws(() => readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "${user_config.host}" }), /no server address yet/);
  for (const bad of ["host; id", "-oProxyCommand=id", "a b", "http://x/"]) {
    assert.throws(() => readConfig({ PALAIA_SETUP_HOST: bad }), ConfigError, bad);
  }
  assert.throws(() => readConfig({ PALAIA_SETUP_HOST: "h.example", PALAIA_SETUP_USER: "root;id" }), ConfigError);
  assert.throws(() => readConfig({ PALAIA_SETUP_HOST: "h.example", PALAIA_SETUP_PORT: "70000" }), ConfigError);
  assert.equal(readConfig({ PALAIA_SETUP_HOST: "h.example", PALAIA_SETUP_PORT: "2222" }).port, 2222);
});

test("a changed server key is accepted only as a well-formed fingerprint from the settings", () => {
  const fp = `SHA256:${"a".repeat(43)}`;
  assert.equal(readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "h.example", PALAIA_SETUP_ACCEPT_HOST_KEY: fp }).acceptHostKey, fp);
  assert.equal(readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "h.example" }).acceptHostKey, "");
  for (const bad of ["SHA256:short", `MD5:${"a".repeat(43)}`, `${fp} x`]) {
    assert.throws(
      () => readConfig({ ...EMPTY, PALAIA_SETUP_HOST: "h.example", PALAIA_SETUP_ACCEPT_HOST_KEY: bad }),
      /Accept a changed server key/,
      bad,
    );
  }
});
