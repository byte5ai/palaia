## OpenClaw LanceDB memory

On the computer that runs OpenClaw, for each agent id from
`openclaw agents list --json`:

```bash
mkdir -p openclaw-ltm
openclaw ltm list --agent main > openclaw-ltm/main.json
```

Repeat the second line for each agent id; the file name names the agent.
Send the files with `source` `openclaw-lancedb`. A file that holds
`"ok": false` is an error from OpenClaw (often a missing `--agent`): read
it, fix the command, export again. The embedding key stays on that
computer; the listing carries no vectors.
