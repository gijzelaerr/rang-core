#!/bin/bash
# driver.sh: issue #499 on nash, inside one exclusive heavy-lock hold.
# Arms: c3 = `ionice -c3` (idle class, the nash rule), c2 = `ionice -c2 -n7`
# (best-effort, lowest level). Both at nice 19, interleaved c3 c2 c3 c2 c3 c2.
# Block P: 2 GB direct-I/O write and read probes, quiet and beside a competitor.
# Block Q: dev-smoke flag, calibrate, apply (tools/dev_bench.py), natural load.
# Block W: the same beside a competitor from the start of calibrate.
# The competitor stands in for another user's job: a direct-I/O writer at
# best-effort level 4 (the default class and level), looping over one 2 GB
# file; its MB/s per pass is the measure of what each arm costs other users.
set -u
R=~/rang-data/outputs/20261212-ionice-499
W=~/Worktrees/rang/ionice-499
PY=$W/.venv/bin/python
RC=$W/.venv/bin/rang-core
I=$R/inputs
BLOCKS=${*:-P Q W}
declare -A PRE=([c3]="ionice -c3" [c2]="ionice -c2 -n7")
foreign() { # %CPU of other users' processes over 2 s
  top -b -n 2 -d 2 -w 200 | awk '/^top -/{n++} n==2 && $1 ~ /^[0-9]+$/ && $2!="gijs"{s+=$9} END{printf "%.0f", s}'
}
log() { echo "$(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) foreign_cpu $(foreign)% psi_io_some_total $(awk '/some/{sub("total=","",$5); printf "%.1f", $5/1e6}' /proc/pressure/io) s | $*" >> $R/driver.log; }
comp_start() { # comp_start <label>: the competitor, until $R/comp.stop exists
  rm -f $R/comp.stop
  ( while [ ! -e $R/comp.stop ]; do
      echo "$(date -u +%FT%TZ) $1 $(ionice -c2 -n4 dd if=/dev/zero of=$R/noise.bin bs=4M count=500 oflag=direct conv=notrunc 2>&1 | tail -1)"
    done >> $R/comp.log ) &
  COMP=$!
}
comp_stop() { touch $R/comp.stop; wait $COMP; rm -f $R/comp.stop "$R/noise.bin"; }
probe() { # probe <arm> <label>: 2 GB direct write, then direct read of it
  local a=$1 f=$R/probe-$1.bin
  local w=$(nice -n 19 ${PRE[$a]} dd if=/dev/zero of=$f bs=4M count=500 oflag=direct 2>&1 | tail -1)
  local r=$(nice -n 19 ${PRE[$a]} dd if=$f of=/dev/null bs=4M iflag=direct 2>&1 | tail -1)
  rm -f "$f"
  log "probe $2 $a class $(nice -n 19 ${PRE[$a]} sh -c 'ionice -p $$') write: $w | read: $r"
}
arm() { # arm <name> <arm> [dev_bench args]
  local n=$1 a=$2
  shift 2
  log "start $n (${PRE[$a]})"
  local s=$(date +%s)
  (cd $W && nice -n 19 ${PRE[$a]} $PY tools/dev_bench.py dev-smoke --fixtures $I/dev-fixtures \
     --d-cfg $I/cfg --rang-core $RC --threads 8 --stages flag calibrate apply --out $R/$n "$@") > $R/$n.out 2>&1
  log "end $n rc $? $(( $(date +%s) - s )) s"
  touch $R/$n.end
}
noise_from_calibrate() { # the competitor from the arm's calibrate.log to its bench.json
  local d=$R/$1
  for i in $(seq 1 6000); do [ -e $d/calibrate.log ] && break; sleep 0.2; done
  comp_start $1
  for i in $(seq 1 12000); do [ -e $d/bench.json ] && break; sleep 0.2; done
  comp_stop
}
log "driver start blocks: $BLOCKS; cgroup $(cat /proc/self/cgroup); own class $(ionice -p $$); nice $(nice)"
iostat -dxmt 10 sda > $R/iostat-$(date +%H%M%S).log 2>&1 &
IOSTAT=$!
for b in $BLOCKS; do
  case $b in
  P)
    for i in 1 2 3; do for a in c3 c2; do probe $a quiet$i; done; done
    comp_start alone; sleep 20; comp_stop
    for i in 1 2 3; do for a in c3 c2; do
      comp_start beside-$a$i; sleep 4; probe $a comp$i; comp_stop
    done; done
    ;;
  Q)
    for i in 1 2 3; do for a in c3 c2; do
      if [ -e $R/q-c3-1/bench.json ] && [ $a$i != c31 ]; then arm q-$a-$i $a --expect $R/q-c3-1/bench.json; else arm q-$a-$i $a; fi
    done; done
    ;;
  W)
    for i in 1 2 3; do for a in c3 c2; do
      noise_from_calibrate w-$a-$i & N=$!
      arm w-$a-$i $a --expect $R/q-c3-1/bench.json
      wait $N
    done; done
    ;;
  X1|X2|X3)
    # Block X (added after W: there the competitor stopped after one pass,
    # because bench.json exists from the first stage on). One pair per lock
    # hold; the competitor runs from calibrate.log to the end of the arm.
    i=${b#X}
    order="c3 c2"; [ $i = 2 ] && order="c2 c3"
    for a in $order; do
      n=x-$a-$i
      ( for k in $(seq 1 6000); do [ -e $R/$n/calibrate.log ] && break; sleep 0.2; done
        comp_start $n
        for k in $(seq 1 12000); do [ -e $R/$n.end ] && break; sleep 0.2; done
        comp_stop ) & N=$!
      arm $n $a --expect $R/q-c3-1/bench.json
      wait $N
    done
    ;;
  esac
done
kill $IOSTAT
log "driver end"
touch $R/DONE-$(echo $BLOCKS | tr -d " ")
