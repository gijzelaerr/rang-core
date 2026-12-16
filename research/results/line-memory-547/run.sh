#!/bin/sh
# run.sh TAG: every case in a fresh process; JSON lines to TAG.jsonl
set -e
here=$(dirname "$0")
: > "$here/$1.jsonl"
for c in imc-j-asc-0 imc-n-asc-0 imc-j-desc-0 imc-j-asc-20 sc; do
  python "$here/bench.py" "${TMPDIR:-/tmp}/lm547" "$c" | tee -a "$here/$1.jsonl"
done
