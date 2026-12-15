/**
 * The setup extension's tools (issue #656): look at the server, start the
 * installer, follow it. Each tool opens one SSH connection, runs fixed
 * commands from `commands.mjs` through it, and closes it again.
 */
import crypto from "node:crypto";

import {
  CHECK_OPTIONS,
  INSTALL_OPTIONS,
  OptionError,
  checkCommand,
  factsCommand,
  installCommand,
  newSetupCode,
  progressCommand,
} from "./commands.mjs";
import { readConfig } from "./config.mjs";
import { blockerFromFacts, parseFacts, parseProgress, stateOf, summarize } from "./progress.mjs";
import { Connection } from "./remote.mjs";

const FINGERPRINT_RE = /^SHA256:[A-Za-z0-9+/]{43}$/;

const TRUST_FIELD = {
  type: "string",
  description:
    "Only after the server's identity changed and the person confirmed that this server was set up again: the new " +
    "fingerprint exactly as the error named it (SHA256:…). Never on your own.",
};

const NAME_FIELD = {
  type: "string",
  description: "palaia's name in the person's private network (Tailscale), e.g. palaia: lowercase letters, digits, dashes.",
};
const PORT_FIELD = (what) => ({ type: "integer", minimum: 1, maximum: 65535, description: what });

function takeTrust(args) {
  const { trust_new_host_key: trust, ...rest } = args || {};
  if (trust !== undefined && (typeof trust !== "string" || !FINGERPRINT_RE.test(trust))) {
    throw new OptionError("trust_new_host_key must be a fingerprint like SHA256:… exactly as the error named it.");
  }
  return { trust: trust || "", rest };
}

async function withConnection(trust, deps, work) {
  const config = deps.readConfig();
  const conn = deps.connect(config, trust);
  await conn.connect();
  try {
    return await work(conn, config);
  } finally {
    conn.close();
  }
}

function header(conn, config, facts) {
  const lines = [
    `server: ${config.host} port ${config.port}, logged in as ${config.user} with ${conn.loginUsed}`,
  ];
  if (conn.hostKey) lines.push(`server key: ${conn.hostKey.status} (${conn.hostKey.fingerprint})`);
  if (facts) {
    lines.push(`system: ${facts.system || "unknown"}, ${facts.distribution || "unknown distribution"}`);
    lines.push(
      `admin rights: ${facts.admin === "root" ? "root" : facts.admin === "sudo" ? "sudo without a password" : "none"}`,
    );
  }
  if (conn.notes && conn.notes.length) lines.push(`note: ${conn.notes.join(" ")}`);
  return lines;
}

const defaultDeps = {
  readConfig: () => readConfig(),
  connect: (config, trust) => new Connection(config, { trustNewKey: trust }),
  randomBytes: (n) => crypto.randomBytes(n),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
};

export function buildTools(overrides = {}) {
  const deps = { ...defaultDeps, ...overrides };

  const checkServer = {
    name: "check_server",
    title: "Check the server",
    description:
      "Logs in to the server named in the extension's settings and runs palaia's check, which only looks and changes " +
      "nothing: the system, whether this login may install, whether palaia is there already, what else runs there, " +
      "what palaia would share or change, and whether the server is new. Run it first and tell the person what it " +
      "found, in plain words.",
    inputSchema: {
      type: "object",
      properties: {
        name: NAME_FIELD,
        install_port: PORT_FIELD("Only when the check's options line names PALAIA_INSTALL_PORT: that port."),
        cloud_port: PORT_FIELD("Only when the check's options line names PALAIA_CLOUD_PORT: that port."),
        trust_new_host_key: TRUST_FIELD,
      },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
    async handler(args) {
      const { trust, rest } = takeTrust(args);
      const check = checkCommand(rest);
      return withConnection(trust, deps, async (conn, config) => {
        const facts = parseFacts((await conn.run(factsCommand(), { timeoutMs: 20000 })).output);
        const lines = header(conn, config, facts);
        const blocker = blockerFromFacts(facts);
        if (blocker) {
          lines.push(`cannot install here: ${blocker}`);
          return lines.join("\n");
        }
        const result = await conn.run(check, { timeoutMs: 120000 });
        lines.push("", "palaia's check (it changed nothing):", result.output.trimEnd());
        if (result.timedOut) lines.push("(the check did not finish within two minutes; run it again.)");
        else if (result.code !== 0) lines.push(`(the check ended with exit status ${result.code}.)`);
        lines.push(
          "",
          "next: tell the person what runs there and what palaia would share or change. If palaia is there, ask " +
            "whether to update it (keeps everything) or start fresh (deletes palaia's data after a backup). Then " +
            "start_install with the options the check's last line names.",
        );
        return lines.join("\n");
      });
    },
  };

  const startInstall = {
    name: "start_install",
    title: "Install or update palaia",
    description:
      "Starts palaia's installer on the server: it installs palaia, or updates it when it is there already (keeping " +
      "its data). The install runs on the server on its own; this tool returns once it started, with the setup code. " +
      "Follow it with install_progress. Only after check_server, and only after the person agreed to install.",
    inputSchema: {
      type: "object",
      properties: {
        name: NAME_FIELD,
        cloud: {
          type: "string",
          enum: ["on", "off"],
          description:
            "Cloud access (AI apps on the internet reach palaia): 'off' only when the person wants palaia private; " +
            "leave it out to keep the installer's default or the earlier choice on this server.",
        },
        install_port: PORT_FIELD("Only when the check's options line names PALAIA_INSTALL_PORT: that port."),
        cloud_port: PORT_FIELD("Only when the check's options line names PALAIA_CLOUD_PORT: that port."),
        setup_code: {
          type: "string",
          description: "Leave out: the extension makes a new setup code. Only to reuse one the person already has.",
        },
        start_fresh: {
          type: "boolean",
          description:
            "true only after the person agreed to start from scratch: palaia's memories, settings and account are " +
            "deleted after a backup. Never for an update.",
        },
        trust_new_host_key: TRUST_FIELD,
      },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: false, openWorldHint: true },
    async handler(args) {
      const { trust, rest } = takeTrust(args);
      const code = rest.setup_code || newSetupCode(deps.randomBytes);
      const install = installCommand({ ...rest, setup_code: code });
      return withConnection(trust, deps, async (conn, config) => {
        const facts = parseFacts((await conn.run(factsCommand(), { timeoutMs: 20000 })).output);
        const lines = header(conn, config, facts);
        const blocker = blockerFromFacts(facts);
        if (blocker) throw new Error([...lines, `cannot install here: ${blocker}`].join("\n"));
        const started = /the install runs on its own now/;
        const already = /install started earlier is still running/;
        const result = await conn.run(install, {
          timeoutMs: 45000,
          until: (out) => started.test(out) || already.test(out),
        });
        const output = result.output.trimEnd();
        if (already.test(output)) {
          lines.push(
            "state: an install started earlier is still running on this server; no second one was started.",
            "next: call install_progress to follow it (its setup code is in its log).",
          );
        } else if (started.test(output)) {
          lines.push(
            "state: the installer runs on the server now, on its own: closing this chat or losing the connection does not stop it.",
            `setup code: ${code}`,
            "next: call install_progress until it shows the setup page's address (within about five minutes), then tell the person the address and the setup code.",
          );
        } else if (result.timedOut) {
          lines.push("state: the installer is still starting.", "next: call install_progress in a moment.");
        } else {
          throw new Error(
            [...lines, `the installer did not start (exit status ${result.code}). What it said:`, output].join("\n"),
          );
        }
        if (output) lines.push("", "installer:", output);
        return lines.join("\n");
      });
    },
  };

  const installProgress = {
    name: "install_progress",
    title: "Follow the install",
    description:
      "Reads how the install on the server stands: its state, the setup page's address and code once the page is " +
      "open, palaia's address once it is done, errors, and the new lines of its log. Pass the previous answer's " +
      "next_from to get only new lines. It waits up to wait_seconds for news while the install runs.",
    inputSchema: {
      type: "object",
      properties: {
        from: { type: "integer", minimum: 0, description: "The previous answer's next_from; 0 or left out: from the start." },
        wait_seconds: { type: "integer", minimum: 0, maximum: 40, description: "How long to wait for new lines (default 20)." },
        trust_new_host_key: TRUST_FIELD,
      },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
    async handler(args) {
      const { trust, rest } = takeTrust(args);
      for (const key of Object.keys(rest)) {
        if (key !== "from" && key !== "wait_seconds") throw new OptionError(`unknown option: ${key}`);
      }
      let from = rest.from === undefined ? 0 : rest.from;
      progressCommand(from); // checks the offset before anything connects
      const wait = rest.wait_seconds === undefined ? 20 : rest.wait_seconds;
      if (!Number.isInteger(wait) || wait < 0 || wait > 40) throw new OptionError("wait_seconds must be 0 to 40.");
      return withConnection(trust, deps, async (conn, config) => {
        const facts = parseFacts((await conn.run(factsCommand(), { timeoutMs: 20000 })).output);
        const lines = header(conn, config, facts);
        if (facts.admin === "none") throw new Error([...lines, `cannot read the install: ${blockerFromFacts(facts)}`].join("\n"));
        const deadline = Date.now() + wait * 1000;
        let progress;
        for (;;) {
          progress = parseProgress((await conn.run(progressCommand(from), { timeoutMs: 20000 })).stdout);
          if (progress.size !== null && progress.size < from) {
            // A new install started its log afresh: read it from the start.
            from = 0;
            continue;
          }
          if (progress.logBytes || !progress.running || Date.now() >= deadline) break;
          await deps.sleep(3000);
        }
        const summary = summarize(progress.marks);
        const { state, next } = stateOf({ running: progress.running, status: progress.status, summary });
        if (!progress.readable && state === "not_started") {
          lines.push("state: not_started", "next: no install log on this server yet. Use start_install.");
          return lines.join("\n");
        }
        lines.push(`state: ${state}`);
        if (progress.status !== null) lines.push(`exit status: ${progress.status}`);
        if (summary.setupPage) lines.push(`setup page: ${summary.setupPage}`);
        if (summary.code) lines.push(`setup code: ${summary.code}`);
        if (summary.address) lines.push(`palaia's address: ${summary.address}`);
        if (summary.cloudLink) {
          lines.push(
            `cloud access needs the person's approval in Tailscale once: ${summary.cloudLink} (give them this link).`,
          );
        }
        for (const error of summary.errors) lines.push(`error: ${error}`);
        for (const warning of summary.warnings) lines.push(`warning: ${warning}`);
        const nextFrom = from + progress.logBytes;
        lines.push(`next_from: ${nextFrom}`, `next: ${next}`);
        if (progress.log) lines.push("", "new log lines:", progress.log.trimEnd());
        return lines.join("\n");
      });
    },
  };

  return [checkServer, startInstall, installProgress];
}

export { CHECK_OPTIONS, INSTALL_OPTIONS };
