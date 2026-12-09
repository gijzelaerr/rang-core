# SPDX-License-Identifier: MIT
# sourced by flag.sh, apply.sh, image.sh: restore flags, evict the page cache, run under time/procmon/py-spy
R=~/rang-data/outputs/20261209-profile-full; B=~/Build/tmp/20261209-profile-full; V=$B/venv/bin
MS=${MS:-$R/D/1752418159.ms}
note() { echo "$*" >> notes.txt; }
restore() {  # restore <flagversion|none>
  [ "$1" = none ] && { note "restore: skipped"; return; }
  $V/python -c "from rang.core_writeback import restore_flags; print('restore $1:', restore_flags('$MS','$1'))" >> notes.txt 2>&1
}
evict() {
  sync
  fincore -b $MS/table.f* 2>/dev/null | awk 'NR>1{c+=$1}END{print "fincore before evict: cached", c/1e9, "GB"}' >> notes.txt
  for f in $MS/table.f*; do dd if=$f iflag=nocache count=0 status=none; done
  fincore -b $MS/table.f* 2>/dev/null | awk 'NR>1{c+=$1}END{print "fincore after evict: cached", c/1e9, "GB"}' >> notes.txt
}
launch() {  # launch <procmon interval> <command...>
  local iv=$1; shift
  note "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) RAYON_NUM_THREADS=${RAYON_NUM_THREADS:-unset} RANG_HEAVY_LOCK_HELD=${RANG_HEAVY_LOCK_HELD:-unset}"
  note "argv: $*"
  /usr/bin/time -v -o time.txt "$@" > stage.log 2>&1 &
  local P=$!
  $V/python $R/procmon.py $P procmon.tsv $iv &
  wait $P; echo $? > rc
  note "end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) rc $(cat rc)"
}
