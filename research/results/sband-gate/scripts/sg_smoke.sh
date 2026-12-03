#!/bin/bash
# SPDX-License-Identifier: MIT
# Section 8.1 of research/sband-gate.md on both development MSs, and nothing else:
# the MS map against section 2's lists, `rang-core config check` of each frozen
# file against its MS with the frozen wheel, the token search. No DATA, FLAG or
# WEIGHT value is read. The MSs are opened read-only where they are; a
# marker file and `find -newer` show that nothing in them changed.
#   bash sg_smoke.sh      -> $RR/smoke81/ ; rc 0 only if every check passes
bad=0
export RR=${RR:-$HOME/rang-data/outputs/20261202-sband-run}
O=$RR/smoke81
mkdir -p "$O"
exec > >(tee "$O/smoke81.txt") 2>&1
date -Is
here=$(cd "$(dirname "$0")" && pwd)
touch "$O/marker"
sleep 2
for b in S0 S1; do
  SG_BLOCK=$b
  source "$here/sg_env.sh"
  tree_is_wheel || bad=1
  ms=$INROOT/$CB/dev/$CB-dev.ms
  rec=$SGF/$CB
  mkdir -p "$RR/$b/cfg"
  cp -n "$SGF/$CFGN.yaml" "$SGF/$CFGN-3c.yaml" "$E2N/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$RR/$b/cfg/"
  echo "== $b $CB"
  "$WPY" -I "$here/sg_mapcheck.py" "$b" "$ms" "$rec/ms-map.json" || bad=1
  for f in $CFGN $CFGN-3c; do
    echo "-- config check $f.yaml"
    "$WPY" -m rang.core_cli config check "$RR/$b/cfg/$f.yaml" "$ms" 2>&1 | tee "$O/$f.txt"
    rc=${PIPESTATUS[0]}
    case $f in *-3c) want="valid for image" ;; *) want="valid for flag, calibrate, apply, image, selfcal" ;; esac
    if [ "$rc" = 0 ] && grep -q "$want\$\|$want[^,]" "$O/$f.txt"; then echo "OK $f: $want"; else echo "FAILED $f rc=$rc"; bad=1; fi
  done
  # names of files only, never their text
  hits=$(grep -l -r -E "token=|eyJ[A-Za-z0-9._-]{20,}" "$INROOT/$CB/dev/receipts" "$INROOT/$CB/dev/"*.log 2> /dev/null)
  subs=$(grep -l -a -r -E "token=|eyJ[A-Za-z0-9._-]{20,}" "$ms"/*/ "$ms"/table.dat "$ms"/table.info 2> /dev/null)
  if [ -z "$hits$subs" ]; then echo "OK token search: nothing in the logs, receipts, subtables"; else echo "FAILED token search in: $hits $subs"; bad=1; fi
  n=$(find "$ms" -newer "$O/marker" | wc -l)
  echo "files of the MS changed since the start: $n"
  [ "$n" = 0 ] || bad=1
  ls -d "$ms".* 2> /dev/null && bad=1
done
date -Is
echo "smoke 8.1 bad=$bad"
exit $bad
