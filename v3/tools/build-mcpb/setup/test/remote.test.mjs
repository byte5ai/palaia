// The SSH layer's own limits (issue #1093): a command the server never
// confirms ends the call when its time is up, instead of hanging the tool.

import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import ssh2 from "ssh2";

import { ed25519KeyPair } from "./keys.mjs";

import { factsCommand } from "../server/commands.mjs";
import { Connection, isPasswordRound } from "../server/remote.mjs";

const { Server } = ssh2;

test("a command the server never confirms fails when its time is up", { timeout: 15000 }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "palaia-setup-remote-"));
  const seen = { exec: 0, closed: false };
  const server = new Server({ hostKeys: [ed25519KeyPair().private] }, (client) => {
    client.on("error", () => {});
    client.on("authentication", (ctx) => (ctx.method === "password" ? ctx.accept() : ctx.reject(["password"])));
    client.on("close", () => {
      seen.closed = true;
    });
    client.on("ready", () => {
      client.on("session", (accept) => {
        // Takes the request and never answers it, keeping the connection open.
        accept().on("exec", () => {
          seen.exec += 1;
        });
      });
    });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const conn = new Connection({
      host: "127.0.0.1",
      port: server.address().port,
      user: "tester",
      password: "secret",
      keyFile: "",
      keyPassphrase: "",
      sshDir: path.join(dir, "ssh"),
      agent: "",
      acceptHostKey: "",
      pinFile: path.join(dir, "state", "known_hosts"),
    });
    await conn.connect();
    const start = Date.now();
    await assert.rejects(conn.run(factsCommand(), { timeoutMs: 500 }), /did not take the command within \d+ seconds/);
    assert.ok(Date.now() - start < 5000);
    assert.equal(seen.exec, 1);
    // The connection is closed: nothing is left open on the server.
    for (let i = 0; i < 50 && !seen.closed; i += 1) await new Promise((r) => setTimeout(r, 50));
    assert.equal(seen.closed, true);
  } finally {
    await new Promise((resolve) => server.close(resolve));
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("a user or server name changes no word of the prompt itself (#1259)", () => {
  const asks = (prompt, user, host = "server.example.com") =>
    isPasswordRound("", "", [{ prompt, echo: false }], [user, host]);
  // The prompt's own words, with an account name that is part of them.
  for (const user of ["pass", "pa", "word", "password", "tim", "new", "s"]) assert.equal(asks("Password: ", user), true, user);
  assert.equal(asks("Mot de passe : ", "passe"), true);
  for (const [prompt, user] of [
    ["One-time password: ", "tim"],
    ["One-time password: ", "one-time"],
    ["PIN + Password: ", "pi"],
    ["PIN + Password: ", "pin"],
    ["New password: ", "new"],
    ["New password for tim: ", "new"],
    ["One-time password for tim: ", "tim"],
    ["Password for new token: ", "new"],
    ["(OTP)tim@server.example.com password: ", "tim"],
    ["PIN for password: ", "password"],
  ]) {
    assert.equal(asks(prompt, user), false, `${prompt} (${user})`);
  }
  // Where the name can only be the name, it is no word of the prompt.
  for (const [prompt, user, host] of [
    ["new@server.example.com's password: ", "new"],
    ["Password for new: ", "new"],
    ["Password for user `pin': ", "pin"],
    ["Passwort für code: ", "code"],
    ["Password for token on code.example.com: ", "token", "code.example.com"],
    ["code.example.com's password: ", "tim", "code.example.com"],
    ["code's password: ", "tim", "code"],
    ["(tim@otp) Password: ", "tim", "otp"],
    ["root@[fe80::1]'s password: ", "root", "fe80::1"],
  ]) {
    assert.equal(asks(prompt, user, host), true, `${prompt} (${user})`);
  }
});
