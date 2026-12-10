#!/usr/bin/env bash
set -euo pipefail

[[ $# -eq 1 && -f $1 ]] || { echo "Usage: $0 <plan-file>" >&2; exit 1; }

tmp="$1.tmp"
# On action lines: strip trailing whitespace, then replace spaces with underscores
sed '/^(/ { s/[[:space:]]*$//; s/ /_/g; }' "$1" > "$tmp"
mv "$tmp" "$1"