## Hindsight

With the Hindsight CLI pointed at the bank's server (`hindsight
configure`). For Hermes, the bank is `bank_id` in
`$HERMES_HOME/hindsight/config.json` (`hermes` by default). Send the files
with the folder named after the bank (`hermes/memories-0.json`): the
answer itself does not name the bank.

```bash
bank=hermes
mkdir -p "hindsight-export/$bank"
offset=0
while :; do
  file="hindsight-export/$bank/memories-$offset.json"
  hindsight memory list "$bank" -o json -l 1000 -s "$offset" > "$file"
  python3 -c 'import json, sys; sys.exit(len(json.load(open(sys.argv[1]))["items"]) < 1000)' "$file" || break
  offset=$((offset + 1000))
done
```
