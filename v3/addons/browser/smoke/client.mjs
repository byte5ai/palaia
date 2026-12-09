// Minimal MCP client for smoke-test.sh, run with the image's own node from a
// second container: `node - <mcp-url> <command> [value]` with this file on
// stdin. Speaks streamable HTTP directly (no SDK), prints what it saw, and
// exits non-zero on any mismatch.
//
// Commands:
//   basic         initialize, list tools, navigate to https://example.com,
//                 expect the page title "Example Domain"
//   set <value>   navigate, store <value> in a cookie and in localStorage
//   get <value>   navigate, expect <value> in both
//   listed        with site access limited to example.com: navigate there,
//                 expect a request from the page to https://example.org
//                 refused while one to example.com loads, then expect
//                 https://example.org refused as a page

const [url, command, value] = process.argv.slice(2);
let sessionId;
let nextId = 1;

async function rpc(method, params, { notify = false } = {}) {
  const body = { jsonrpc: '2.0', method, params };
  if (!notify) body.id = nextId++;
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json, text/event-stream',
      ...(sessionId ? { 'mcp-session-id': sessionId } : {}),
    },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(90_000),
  });
  sessionId ??= res.headers.get('mcp-session-id');
  const text = await res.text();
  if (!res.ok) throw new Error(`${method}: HTTP ${res.status} ${text.slice(0, 300)}`);
  if (notify) return undefined;
  // The answer comes as plain JSON or as server-sent events; take the
  // message that carries our id.
  const messages = (res.headers.get('content-type') || '').includes('text/event-stream')
    ? text.split('\n').filter((l) => l.startsWith('data:')).map((l) => JSON.parse(l.slice(5)))
    : [JSON.parse(text)];
  const msg = messages.find((m) => m.id === body.id);
  if (!msg) throw new Error(`${method}: no response in ${text.slice(0, 300)}`);
  if (msg.error) throw new Error(`${method}: ${JSON.stringify(msg.error)}`);
  return msg.result;
}

async function tool(name, args) {
  const result = await rpc('tools/call', { name, arguments: args });
  const text = (result.content || []).filter((c) => c.type === 'text').map((c) => c.text).join('\n');
  if (result.isError) throw new Error(`${name} failed: ${text.slice(0, 500)}`);
  return text;
}

function expect(cond, what) {
  if (!cond) throw new Error(`expected ${what}`);
}

async function main() {
  const init = await rpc('initialize', {
    protocolVersion: '2025-06-18',
    capabilities: {},
    clientInfo: { name: 'palaia-addon-browser-smoke', version: '1' },
  });
  await rpc('notifications/initialized', {}, { notify: true });
  console.log(`initialize: ${init.serverInfo.name} ${init.serverInfo.version}, protocol ${init.protocolVersion}`);

  if (command === 'basic') {
    const { tools } = await rpc('tools/list', {});
    console.log(`tools/list: ${tools.length} tools`);
    expect(tools.some((t) => t.name === 'browser_navigate'), 'a browser_navigate tool');
    // It runs arbitrary code in the MCP server's process; mcp-server.cjs
    // withholds it.
    expect(!tools.some((t) => t.name === 'browser_run_code_unsafe'), 'no browser_run_code_unsafe tool');
    console.log('tools/list: browser_run_code_unsafe withheld');
  }

  const nav = await tool('browser_navigate', { url: 'https://example.com' });
  const titleLine = nav.split('\n').find((l) => l.includes('Page Title')) || '';
  console.log(`browser_navigate: ${titleLine.trim()}`);
  expect(titleLine.includes('Example Domain'), 'page title "Example Domain"');

  if (command === 'listed') {
    const out = await tool('browser_evaluate', {
      function: `async () => {
        const probe = (u) => fetch(u, { mode: 'no-cors', cache: 'no-store' }).then(() => 'ok', () => 'blocked');
        return 'other=' + await probe('https://example.org/') + ' same=' + await probe('https://example.com/');
      }`,
    });
    const line = out.split('\n').find((l) => l.includes('other=')) || out;
    console.log(`requests from the page: ${line.trim()}`);
    expect(out.includes('other=blocked'), 'a request to example.org refused');
    expect(out.includes('same=ok'), 'a request to example.com allowed');
    // Last: the refused page leaves Chromium on its error page.
    const refused = await tool('browser_navigate', { url: 'https://example.org' }).then(
      (text) => `loaded: ${text.slice(0, 200)}`,
      (err) => err.message,
    );
    const reason = refused.split('\n').find((l) => l.includes('ERR_')) || refused.split('\n')[0];
    console.log(`browser_navigate https://example.org: ${reason.trim().slice(0, 160)}`);
    expect(refused.includes('ERR_BLOCKED_BY_ADMINISTRATOR'), 'example.org refused as a page');
  } else if (command === 'set') {
    await tool('browser_evaluate', {
      function: `() => { document.cookie = 'palaia_smoke=${value}; max-age=86400; path=/'; localStorage.setItem('palaia_smoke', '${value}'); }`,
    });
    console.log(`set cookie and localStorage to ${value}`);
  } else if (command === 'get') {
    const out = await tool('browser_evaluate', {
      function: `() => document.cookie + ' | ' + localStorage.getItem('palaia_smoke')`,
    });
    const line = out.split('\n').find((l) => l.includes('palaia_smoke') || l.includes('|')) || out;
    console.log(`read back: ${line.trim()}`);
    expect(out.includes(`palaia_smoke=${value}`), `cookie palaia_smoke=${value}`);
    expect(out.includes(`| ${value}`), `localStorage palaia_smoke=${value}`);
  }

  // After `set` the session stays open on purpose: the browser keeps running,
  // so the restart that follows proves the profile is flushed on SIGTERM.
  if (command !== 'set') {
    await fetch(url, { method: 'DELETE', headers: { 'mcp-session-id': sessionId } }).catch(() => {});
  }
}

main().catch((err) => {
  console.error(`FAIL: ${err.message}`);
  process.exit(1);
});
