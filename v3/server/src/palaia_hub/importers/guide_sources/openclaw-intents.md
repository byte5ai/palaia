## OpenClaw standing intents

OpenClaw keeps standing intents ("when X comes up, remind me of Y") only in
each agent's database; the owner-only `intent` tool lists them. On the
computer that runs OpenClaw, with its Gateway running, ask its Tools invoke
API once per agent id from `openclaw agents list --json`:

```bash
mkdir -p openclaw-intents
token="${OPENCLAW_GATEWAY_TOKEN:-$(node -p 'require(require("os").homedir() + "/.openclaw/openclaw.json").gateway?.auth?.token ?? ""')}"
for agent in main; do
  printf 'Authorization: Bearer %s\n' "$token" |
    curl -sS --connect-timeout 10 --max-time 120 -X POST \
      "http://127.0.0.1:${OPENCLAW_GATEWAY_PORT:-18789}/tools/invoke" \
      -H @- -H "Content-Type: application/json" \
      -d "{\"tool\": \"intent\", \"args\": {\"action\": \"list\"}, \"agentId\": \"$agent\"}" \
      > "openclaw-intents/$agent.json" ||
    { echo "export of agent $agent failed: start the Gateway, then run these lines again" >&2; break; }
done
```

Put every agent id after `for agent in`. The Gateway's token stays in
`token` on that computer: never send it, print it or put it in a file;
curl reads it from its input (`-H @-`), so other users of the computer
cannot see it in the process list. A Gateway that does not answer stops
the export after two minutes with the line to run again.
With `gateway.auth.mode` `password`, use the password instead
(`OPENCLAW_GATEWAY_PASSWORD`); with another `gateway.port`, set
`OPENCLAW_GATEWAY_PORT`. Send the files with `source` `openclaw-intents`.
A file that holds `"ok": false` or `"Unauthorized"` is an error from the
Gateway (an unknown agent id, a wrong token): read it, fix the command,
export again.
