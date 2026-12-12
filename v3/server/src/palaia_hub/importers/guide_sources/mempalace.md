## MemPalace facts

Connected to MemPalace yourself: call `mempalace_kg_timeline` without
`entity`, `limit` 100, `offset` 0, 100, 200, ... until `offset` reaches the
answer's `total`, and save each answer's text unchanged as its own file
(`kg-timeline-000.json`, `kg-timeline-100.json`, ...). Otherwise the user
runs this where MemPalace is installed (`python` is MemPalace's; `--palace
<path>` after `mempalace.mcp_server` for another palace; raise `9900` for
more than 10,000 facts):

```bash
mkdir -p mempalace-kg
{
  echo '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"palaia-export","version":"1"}}}'
  for offset in $(seq 0 100 9900); do
    echo "{\"jsonrpc\":\"2.0\",\"id\":$((offset + 1)),\"method\":\"tools/call\",\"params\":{\"name\":\"mempalace_kg_timeline\",\"arguments\":{\"limit\":100,\"offset\":$offset}}}"
  done
} | python -m mempalace.mcp_server > mempalace-kg/kg-timeline.jsonl
```

Send every page of one listing in the same call, nothing else of
MemPalace's: pages missing from a call are reported as missing.
