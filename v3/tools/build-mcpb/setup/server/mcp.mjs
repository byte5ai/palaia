/**
 * A small MCP server over stdio (newline-delimited JSON-RPC 2.0), enough for
 * the setup extension's three tools: initialize, ping, tools/list and
 * tools/call. Written with Node's own modules only, so the extension bundles
 * no MCP SDK; the one dependency it ships is `ssh2`.
 *
 * stdout carries the protocol and nothing else; every diagnostic goes to
 * stderr.
 */
import readline from "node:readline";

/** Protocol versions this server speaks; it answers with the client's when it knows it. */
export const PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];

export function log(message) {
  process.stderr.write(`palaia-setup: ${message}\n`);
}

/**
 * Serves `tools` ({ name, description, inputSchema, annotations, handler })
 * on the given streams until stdin closes.
 */
export function serve({ name, version, instructions, tools, stdin = process.stdin, stdout = process.stdout }) {
  const byName = new Map(tools.map((tool) => [tool.name, tool]));
  const write = (message) => stdout.write(`${JSON.stringify(message)}\n`);
  const reply = (id, result) => write({ jsonrpc: "2.0", id, result });
  const fail = (id, code, message) => write({ jsonrpc: "2.0", id, error: { code, message } });

  async function handle(message) {
    const { id, method, params } = message;
    const isRequest = id !== undefined && id !== null;
    if (!isRequest) return; // notifications (initialized, cancelled) need no answer
    switch (method) {
      case "initialize": {
        const asked = params && params.protocolVersion;
        reply(id, {
          protocolVersion: PROTOCOL_VERSIONS.includes(asked) ? asked : PROTOCOL_VERSIONS[0],
          capabilities: { tools: { listChanged: false } },
          serverInfo: { name, version },
          instructions,
        });
        return;
      }
      case "ping":
        reply(id, {});
        return;
      case "tools/list":
        reply(id, {
          tools: tools.map(({ name: toolName, title, description, inputSchema, annotations }) => ({
            name: toolName,
            title,
            description,
            inputSchema,
            annotations,
          })),
        });
        return;
      case "tools/call": {
        const tool = byName.get(params && params.name);
        if (!tool) {
          fail(id, -32602, `unknown tool: ${params && params.name}`);
          return;
        }
        const args = (params && params.arguments) || {};
        let text;
        let isError = false;
        try {
          text = await tool.handler(args);
        } catch (err) {
          isError = true;
          text = err && err.message ? err.message : String(err);
        }
        reply(id, { content: [{ type: "text", text }], isError });
        return;
      }
      default:
        fail(id, -32601, `method not found: ${method}`);
    }
  }

  const rl = readline.createInterface({ input: stdin, terminal: false });
  rl.on("line", (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let message;
    try {
      message = JSON.parse(trimmed);
    } catch {
      write({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "parse error" } });
      return;
    }
    handle(message).catch((err) => {
      log(`unexpected error: ${err && err.message ? err.message : err}`);
      if (message && message.id !== undefined) fail(message.id, -32603, "internal error");
    });
  });
  return new Promise((resolve) => rl.on("close", resolve));
}
