"""`palaia-proxy.mjs`'s own wire handling, piece by piece (issue #1094).

Each test runs a short Node script that imports the real proxy module and
talks to a stand-in server written in the same script, so the exact moment
a connection breaks, or where a chunk boundary falls, is under the test's
control — something a real hub on the other side cannot be made to do on
cue. The end-to-end proof that the proxy works against a real hub is
``tests/e2e/test_mcpb_proxy.py``.

Skipped, not failed, when ``node`` is not on PATH (CI's Python job has it).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node is not on PATH")

_PROXY = Path(__file__).resolve().parents[3] / "tools" / "build-mcpb" / "proxy" / "palaia-proxy.mjs"


def _run(script: str) -> Any:
    """Run ``script`` as an ES module with the proxy at ``PROXY``; it prints
    one JSON line with its findings."""
    assert _NODE is not None
    source = f"const PROXY = {json.dumps(_PROXY.as_uri())};\n{script}"
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "--input-type=module", "-e", source],
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return json.loads(result.stdout.decode().strip().splitlines()[-1])


def test_a_tool_call_whose_answer_is_lost_is_not_sent_again() -> None:
    """The hub reads the whole request — a Telegram send that went out — and
    the connection breaks before the answer: the proxy used to send it
    again, up to five times. Requests that change nothing still retry."""
    found = _run(
        """
const { HubConnection } = await import(PROXY);
import http from "node:http";
let received = 0;
const server = http.createServer((req, res) => {
  req.resume();
  req.on("end", () => { received++; req.socket.destroy(); });
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const url = `http://127.0.0.1:${server.address().port}/mcp/default/`;
const conn = new HubConnection(url, { getAuthHeader: async () => null, onMessage: () => {} });
const out = {};
try {
  await conn.send({ jsonrpc: "2.0", id: 1, method: "tools/call",
                    params: { name: "telegram_send", arguments: {} } });
} catch (err) { out.callError = err.name; out.callMessage = err.message; }
out.callReceived = received;
received = 0;
try {
  await conn.send({ jsonrpc: "2.0", id: 2, method: "tools/list", params: {} }, { maxAttempts: 2 });
} catch (err) { out.listError = err.code || err.message; }
out.listReceived = received;
server.close();
console.log(JSON.stringify(out));
"""
    )
    assert found["callReceived"] == 1
    assert found["callError"] == "OutcomeUnknownError"
    assert "telegram_send" in found["callMessage"]
    assert "not sent again" in found["callMessage"]
    assert found["listReceived"] == 2


def test_a_tool_call_that_never_reached_the_hub_is_retried() -> None:
    """Nothing listening yet (the hub is restarting): the call never got
    there, so trying again is safe and still happens."""
    found = _run(
        """
const { HubConnection } = await import(PROXY);
import http from "node:http";
import net from "node:net";
const probe = net.createServer();
await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
const port = probe.address().port;
await new Promise((resolve) => probe.close(resolve));
let received = 0;
const server = http.createServer((req, res) => {
  req.resume();
  req.on("end", () => {
    received++;
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { content: [] } }));
  });
});
// The hub comes up while the proxy is still retrying.
setTimeout(() => server.listen(port, "127.0.0.1"), 300);
const delivered = [];
const conn = new HubConnection(`http://127.0.0.1:${port}/`, {
  getAuthHeader: async () => null, onMessage: (m) => delivered.push(m),
});
await conn.send({ jsonrpc: "2.0", id: 1, method: "tools/call",
                  params: { name: "telegram_send", arguments: {} } });
server.close();
console.log(JSON.stringify({ received, delivered: delivered.length }));
"""
    )
    assert found == {"received": 1, "delivered": 1}


def test_a_character_split_across_two_stream_chunks_arrives_whole() -> None:
    """An answer streamed as server-sent events can be cut inside a UTF-8
    character; decoding each chunk on its own turned both halves into
    replacement characters."""
    found = _run(
        """
const { HubConnection } = await import(PROXY);
import http from "node:http";
const frame = Buffer.from(
  `data: ${JSON.stringify({ jsonrpc: "2.0", id: 1, result: { text: "Grüße 🦜" } })}\\n\\n`,
  "utf8",
);
const cuts = [frame.indexOf(Buffer.from("ü")) + 1, frame.indexOf(Buffer.from("🦜")) + 2];
const server = http.createServer((req, res) => {
  req.resume();
  req.on("end", async () => {
    res.writeHead(200, { "content-type": "text/event-stream" });
    res.write(frame.subarray(0, cuts[0]));
    await new Promise((r) => setTimeout(r, 50));
    res.write(frame.subarray(cuts[0], cuts[1]));
    await new Promise((r) => setTimeout(r, 50));
    res.end(frame.subarray(cuts[1]));
  });
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const delivered = [];
const conn = new HubConnection(`http://127.0.0.1:${server.address().port}/`, {
  getAuthHeader: async () => null, onMessage: (m) => delivered.push(m),
});
await conn.send({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} });
server.close();
console.log(JSON.stringify({ text: delivered[0].result.text }));
"""
    )
    assert found == {"text": "Grüße 🦜"}


def test_the_sign_in_callback_waits_for_its_own_redirect() -> None:
    """The first local request — any path, any state — used to close the
    callback listener, so the browser's real redirect never arrived."""
    found = _run(
        """
const { startCallbackServer } = await import(PROXY);
import http from "node:http";
const { port, code } = startCallbackServer("s3cr3t-state");
const bound = await port;
const get = (path) => new Promise((resolve, reject) => {
  http.get(`http://127.0.0.1:${bound}${path}`, (res) => { res.resume(); resolve(res.statusCode); })
    .on("error", reject);
});
let settled = null;
code.then((value) => (settled = { code: value }), (err) => (settled = { error: err.message }));
const statuses = [];
statuses.push(await get("/favicon.ico"));
statuses.push(await get("/callback?state=someone-else&code=stolen"));
statuses.push(await get("/callback?code=no-state"));
await new Promise((r) => setTimeout(r, 50));
const before = settled;
statuses.push(await get("/callback?state=s3cr3t-state&code=the-real-code"));
const result = await code;
console.log(JSON.stringify({ statuses, before, result }));
"""
    )
    assert found["statuses"] == [404, 400, 400, 200]
    assert found["before"] is None
    assert found["result"] == "the-real-code"
