#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
stash --version
work=$(mktemp -d /tmp/stash-demo.XXXXXX)
export STASH_DATA_ROOT="$work/state"
export STASH_CONTROL_ROOT="$work/control"
export DO_NOT_TRACK=1

cleanup() {
  stash daemon stop
  rm -rf "$work"
}
trap cleanup EXIT

cat > "$work/stash.toml" <<EOF
version = 1
mount_point = "$work/mount"

[extraction]
enabled = true

[sources.tickets]
kind = "mcp"
description = "Synthetic incident tickets"
command = "python3"
args = ["$PWD/tickets.py"]
EOF

mount_study() {
  stash create study --config "$work/stash.toml"
  for attempt in {1..30}; do
    status=$(stash status study)
    if [[ "$status" == *"state: ready"* ]]; then
      return
    fi
    sleep 1
  done
  printf '%s\n' "$status" >&2
  return 1
}

mount_study
stash tool call study tickets/list_tickets --input '{}' > "$work/preview.txt"
result=("$work"/mount/mcp/tickets/_tools_results/list_tickets/*/content/1.json)
printf '\nFull result and CLI preview (bytes)\n'
wc -c "${result[0]}" "$work/preview.txt"
printf 'Total tickets: '
jq length "${result[0]}"
head -n 9 "$work/preview.txt"
tail -n 1 "$work/preview.txt"

stash note save study --topic "payments incidents" <<'EOF'
The payments service had five timeouts in the synthetic ticket list.

## Key facts
- INC-0437, INC-0812, INC-1090, INC-1533 and INC-1941 belong to payments.
EOF

stash delete study --yes
mount_study
printf '\nAfter remounting, without a second tool call\n'
cat "$work"/mount/local/memories/*/payments-incidents.md
jq -c '.[] | select(.service == "payments")' "${result[0]}" > "$work/payments.jsonl"
cat "$work/payments.jsonl"
wc -c "$work/payments.jsonl"
