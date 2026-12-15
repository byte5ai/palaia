#!/usr/bin/env node
/**
 * palaia setup — a Claude Desktop extension that installs palaia on the
 * person's own Linux server from an ordinary Claude chat (issue #656).
 *
 * Claude Desktop starts this file as a stdio MCP server. Its settings (the
 * manifest's `user_config`: server address, user name, SSH port, key file,
 * passphrase, password) arrive as environment variables; see `config.mjs`.
 * It offers three tools (`tools.mjs`) that log in over SSH and run only the
 * fixed commands in `commands.mjs`: palaia's check, palaia's installer, and
 * a read of the installer's progress. No other command can be sent.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { log, serve } from "./mcp.mjs";
import { buildTools } from "./tools.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

export const INSTRUCTIONS = [
  "palaia setup installs palaia (a self-hosted memory for AI apps) on the person's own Linux server over SSH.",
  "The server's address, user name and password or key live in this extension's settings in Claude Desktop",
  "(the password in the system's secure storage). Never ask for a password, passphrase or key in the chat; if a",
  "login fails, ask the person to correct the extension's settings (Settings > Extensions > palaia setup > Configure).",
  "The whole guided setup is described at https://get.palaia.ai/skill (read it if you can): these tools replace",
  "its Step 3 commands (logging in, the check and the installer line); everything else there still applies.",
  "Order: check_server first and tell the person in plain words what it found; ask before anything changes (update",
  "or start fresh when palaia is there). Before start_install the person needs a free Tailscale account and the",
  "Tailscale app signed in on the device they open palaia from. Then start_install, then install_progress until",
  "it shows the setup page's address and code: give both to the person at once; they open the page, type the code",
  "and log in to Tailscale. Keep calling install_progress (with next_from) until the state is done, then give them",
  "palaia's address. These tools cannot secure the server or run any other command; for that, point to the guide.",
].join(" ");

function version() {
  try {
    return JSON.parse(fs.readFileSync(path.join(HERE, "..", "manifest.json"), "utf8")).version || "0.0.0";
  } catch {
    return "0.0.0";
  }
}

const isMain = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (isMain) {
  log("ready");
  serve({ name: "palaia-setup", version: version(), instructions: INSTRUCTIONS, tools: buildTools() }).then(() =>
    process.exit(0),
  );
}
