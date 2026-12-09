// Docker HEALTHCHECK for the managed browser add-on.
//
// Healthy only when the MCP endpoint answers a real MCP `initialize` request
// over streamable HTTP with a server result. The session it opens is closed
// again right away (HTTP DELETE), so the check leaves nothing behind.
// Chromium itself is started by the entrypoint and watched there: if it
// exits, the add-on stops and Docker restarts it. Uses Node's built-in
// fetch, no extra packages.

const URL_MCP = 'http://127.0.0.1:8931/mcp';
const TIMEOUT_MS = 4000;

async function main() {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  const res = await fetch(URL_MCP, {
    method: 'POST',
    signal,
    headers: {
      'content-type': 'application/json',
      accept: 'application/json, text/event-stream',
    },
    body: JSON.stringify({
      jsonrpc: '2.0',
      id: 1,
      method: 'initialize',
      params: {
        protocolVersion: '2025-06-18',
        capabilities: {},
        clientInfo: { name: 'palaia-healthcheck', version: '1' },
      },
    }),
  });
  const body = await res.text();
  const sessionId = res.headers.get('mcp-session-id');
  if (sessionId) {
    await fetch(URL_MCP, {
      method: 'DELETE',
      signal,
      headers: { 'mcp-session-id': sessionId },
    }).catch(() => {});
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  if (!body.includes('"serverInfo"')) throw new Error('no initialize result in response');
}

main().then(
  () => process.exit(0),
  (err) => {
    console.error(`unhealthy: ${err.message}`);
    process.exit(1);
  },
);
