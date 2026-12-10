#!/usr/bin/env bash
# Issue #448 dev_bench runs on nash. Every run writes a new directory under $R.
#   bench.sh hist               shape histogram, dev-smoke flag + calibrate
#   bench.sh ident ARM [EXPECT] dev-smoke, every stage, hashes
#   bench.sh flagtime ARM TAG   dev-smoke flag stage alone (CPU from flag.time)
#   bench.sh prep               flagged MS for calibrate timing (main)
#   bench.sh caltime ARM TAG    dev-smoke calibrate on a copy of the prep MS
set -uo pipefail
B=/home/gijs/Build/tmp/20261210-boxfilter-small
R=/home/gijs/rang-data/outputs/20261210-boxfilter-small
DB="$B/venv-main/bin/python $B/src-main/tools/dev_bench.py dev-smoke --threads 8"
load() { echo "$(date -Is) load $(cut -d' ' -f1-3 /proc/loadavg) $*" >> "$R/load.txt"; }
case $1 in
hist)
  mkdir -p "$R/hist-counts"
  RANG_BOXHIST=$R/hist-counts $DB --rang-core "$B/venv-hist/bin/rang-core" \
    --stages flag calibrate --out "$R/hist" > "$R/hist.out" 2>&1 ;;
ident)
  exp=(); [ -n "${3:-}" ] && exp=(--expect "$R/ident-$3/bench.json")
  $DB --rang-core "$B/venv-$2/bin/rang-core" --out "$R/ident-$2" "${exp[@]}" > "$R/ident-$2.out" 2>&1 ;;
flagtime)
  load "flag $2 $3"
  $DB --rang-core "$B/venv-$2/bin/rang-core" --stages flag --out "$R/flag-$2-$3" > "$R/flag-$2-$3.out" 2>&1
  f=$R/flag-$2-$3/flag.time
  printf 'flag\t%s\t%s\t%s\t%s\t%s\n' "$2" "$3" "$(python3 -c "import json;print(json.load(open('$R/flag-$2-$3/bench.json'))['stages']['flag']['seconds'])")" \
    "$(grep 'User time' "$f" | awk '{print $NF}')" "$(grep 'System time' "$f" | awk '{print $NF}')" >> "$R/times.tsv" ;;
prep)
  $DB --rang-core "$B/venv-main/bin/rang-core" --stages flag --keep --out "$R/prep" > "$R/prep.out" 2>&1 ;;
caltime)
  d=$R/cal-$2-$3; mkdir "$d"
  cp -a "$R/prep/dev-smoke.ms" "$d/"
  load "calibrate $2 $3"
  s=$(date +%s.%N)
  RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 /usr/bin/time -v -o "$d/time.txt" \
    "$B/venv-$2/bin/rang-core" calibrate "$R/prep/dev-smoke.yaml" "$d/dev-smoke.ms" --run-dir "$d/run" > "$d/calibrate.log" 2>&1
  rc=$?; e=$(date +%s.%N)
  printf 'calibrate\t%s\t%s\t%s\t%s\t%s\t%s\n' "$2" "$3" "$(python3 -c "print(round($e - $s, 1))")" \
    "$(grep 'User time' "$d/time.txt" | awk '{print $NF}')" "$(grep 'System time' "$d/time.txt" | awk '{print $NF}')" "$rc" >> "$R/times.tsv"
  (cd "$d/run/calibrate" && find . -type f ! -name '*.json' ! -name '*.log' -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  rm -r "$d/dev-smoke.ms" ;;
*) echo "unknown $1"; exit 2 ;;
esac
echo "$(date -Is) done $*"
