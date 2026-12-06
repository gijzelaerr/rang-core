#!/bin/bash
# F8: admission rules of admit.sh against made-up lock states (no job is started, nothing is queued).
A=$(dirname $0)/admit.sh; T=$(mktemp -d); export F8_UHF_SLOTS=16 F8_UHF_GB=48 F8_O=$T LOCK_STATUS=$T/status E3C_STATUS=$T/e3c.md; f=0
st(){ printf 'exclusive: free\nshared: %s/44 slots, %s/320 GB\n%b' "$1" "$2" "$3" > $LOCK_STATUS; }
t(){ want=$1; shift; bash $A "$2" "$3" --room-test; rc=$?; [ $rc = $want ] && echo "ok   $1" || { echo "FAIL $1: rc $rc, want $want"; f=1; }; }
wait3c='- waiting for headroom: 8 slots, 48 GB (+8 slots, +32 GB for the UHF gate)'
bash -c 'exec -a f8-fake-e3c sleep 60' & fake=$!; sleep 1
H='  16 slots 48 GB pid 1: x uhf-gate-20261126\n'
export E3C_PATTERN=f8-fake-e3c; echo "$wait3c" > $E3C_STATUS
st 28 100 "$H";  t 1 "e2n-3c waits and 16 slots / 80 GB are free: F8 does not start" 8 32
st 36 150 "$H";  t 0 "e2n-3c waits but could not start (8 slots free): F8 runs" 8 32
st 28 260 "$H";  t 0 "e2n-3c waits, slots free but not its memory: F8 runs" 8 32
st 28 100 "$H";  echo "- running d-clean" > $E3C_STATUS; t 0 "e2n-3c runs and does not wait: F8 runs" 8 32
echo "$wait3c" > $E3C_STATUS; touch -d '20 minutes ago' $E3C_STATUS; t 0 "stale status: F8 runs" 8 32
touch $E3C_STATUS; kill $fake; wait $fake 2>/dev/null; E3C_PATTERN=f8-no-such-process t 0 "e2n-3c process gone, status still says waiting: F8 runs" 8 32
st 28 100 "$H"'queue 1: ticket\n'; E3C_PATTERN=f8-no-such-process t 1 "a ticket waits in the host lock: F8 does not start" 8 32
st 28 300 "$H";  E3C_PATTERN=f8-no-such-process t 1 "memory does not fit" 8 32
echo "x-train 40" > $T/rebook; st 28 250 "$H"; E3C_PATTERN=f8-no-such-process F8_JOB=x-train t 0 "a rebooked job fits" 8 200
E3C_PATTERN=f8-no-such-process F8_JOB=y-train t 1 "the same booking without a rebook line does not" 8 200
# lent CPU: 44 of 44 booked, H holds 16; BORROW stands in for the lock's own answer
export E3C_PATTERN=f8-no-such-process F8_JOB=B-target-shards-train BORROW=true; : > $T/rebook
st 44 224 "$H"; t 0 "short job, the lock would lend: starts" 8 32
BORROW=false t 1 "short job, the lock would not lend: waits" 8 32
F8_JOB=A0-calibrator-shards-train t 1 "a job of more than 2 h does not borrow" 8 48
F8_JOB=A-target-shards-train t 1 "arm A's target train shards (about 2.7 h) do not borrow" 8 32
t 1 "more than 48 GB does not borrow" 8 64
F8_JOB=S-target-screen-eso-10 t 0 "a screen borrows" 8 32
st 44 290 "$H"; t 1 "memory is never borrowed" 8 48
st 44 224 "$H"'queue 1: ticket
'; t 1 "a waiting ticket goes first" 8 32
st 44 224 '  1 slots 4 GB pid 1: x uhf-gate-20261126
'; t 1 "the gate between two steps: no borrowing" 8 32
bash -c 'exec -a f8-fake-e3c sleep 30' & fake=$!; sleep 1; export E3C_PATTERN=f8-fake-e3c; echo "$wait3c" > $E3C_STATUS
st 44 224 "$H"; t 0 "e2n-3c waits and could not start: borrows" 8 32
st 28 100 "$H"; t 1 "e2n-3c could start now: neither way" 8 32
kill $fake; wait $fake 2>/dev/null
# the smaller reserve for H: 12 free slots, H on 4 (24 + 8 booked)
export E3C_PATTERN=f8-no-such-process BORROW=false H_DONE=$T/hdone; mkdir -p $H_DONE; touch $H_DONE/c3-run
h4='  4 slots 48 GB pid 1: x uhf-gate-20261126
'; A0=A0-target-shards-train; AT=A-target-shards-train; SC=S-target-shards-train
st 32 240 "$h4"
F8_JOB=$A0 t 0 "before restore: A0-target starts" 8 36
F8_JOB=$AT t 1 "before restore: A-target waits for A0-target" 8 36
F8_JOB=$SC t 1 "before restore: the rest waits for A0-target" 8 32
touch $T/$A0.done; F8_JOB=$AT t 0 "A0-target done: A-target starts" 8 36
F8_JOB=$SC t 1 "A0-target done, A-target not: the rest waits" 8 32
touch $T/$AT.failed; F8_JOB=$SC t 0 "both ended: the rest starts" 8 32
F8_JOB=A0-calibrator-shards-train t 1 "no calibrator train shards under the smaller reserve" 8 48
st 32 270 "$h4"; F8_JOB=$SC t 1 "memory H's next steps book is kept (270 + 48 + 16 > 320)" 8 48
st 32 240 "$h4"'  8 slots 36 GB pid 2: x f8-20261128
'; F8_JOB=$SC t 1 "a second F8 job is refused" 8 32
st 24 192 "$h4"; bash -c 'exec -a f8-fake-e3c sleep 30' & fake=$!; sleep 1; echo "$wait3c" > $E3C_STATUS
E3C_PATTERN=f8-fake-e3c F8_JOB=$SC t 1 "e2n-3c waits and could start: it goes first" 8 32; kill $fake; wait $fake 2>/dev/null
st 32 240 "$h4"; touch $H_DONE/restore; F8_JOB=$SC t 1 "after restore: 16 slots kept again" 8 32
rm $H_DONE/restore; H_DONE=$T/none F8_JOB=$SC t 1 "done markers unreadable: 16 slots" 8 32
mkdir $T/empty; H_DONE=$T/empty F8_JOB=$SC t 1 "done directory empty: 16 slots" 8 32
F8_JOB=$SC t 0 "before restore again (control)" 8 32
# jobs trained on glacier's GPU, the order of the shard jobs, P's calibrators after S0
export F8_RETRY=1; st 8 40 ""; B=B-target-train; touch $T/$B.external
F8_JOB=$B t 75 "external: waits for the GPU although there is room" 12 72
touch $T/$B.gpu-done; F8_JOB=$B t 75 "external: gpu-done without weights still waits" 12 72
mkdir -p $T/B-target/train/seed-2; touch $T/B-target/train/seed-2/weights.npz; F8_JOB=$B t 0 "external: weights back, ends well" 12 72
rm $T/$B.gpu-done; touch $T/$B.gpu-failed; F8_JOB=$B t 1 "external: GPU failure is a failure" 12 72
rm -f $T/*-shards-train.*
F8_JOB=B-calibrator-shards-train t 0 "nothing earlier has begun: starts" 8 64
touch $T/A-calibrator-shards-train.begun; F8_JOB=B-calibrator-shards-train t 1 "A-calibrator begun and unfinished goes first" 8 64
F8_JOB=A-calibrator-shards-train t 0 "... and starts itself" 8 64
touch $T/A-calibrator-shards-train.done; F8_JOB=B-calibrator-shards-train t 0 "A-calibrator done: B starts" 8 64
F8_JOB=P-calibrator-shards-train t 1 "P's calibrators wait for the marker" 8 64
touch $T/allow-P-calibrator; F8_JOB=P-calibrator-shards-train t 0 "... and start with it" 8 64
# tau and screens beside a running F8 job; F8's own cap; a step run ahead by now.sh
rm -f $T/*-shards-train.* $H_DONE/restore; AT=A-target-shards-train; touch $T/$AT.begun; TAU=A0-target-tau
R='  8 slots 36 GB pid 2: x f8-20261128\n'; h1='  1 slots 16 GB pid 1: x uhf-gate-20261126\n'
st 28 200 "$h4$R"; F8_JOB=$TAU t 0 "tau starts beside a running F8 job" 8 48
F8_JOB=S-target-shards-train t 1 "a shard job does not" 8 36
st 37 200 "$h1$R"; F8_JOB=$TAU BORROW=true t 0 "tau on lent CPU with H on 1 slot" 8 48
F8_JOB=S-target-shards-train BORROW=true t 1 "a shard job on lent CPU needs H on 16" 8 36
F8_JOB=$TAU BORROW=false t 1 "the lock would not lend: tau waits" 8 48
st 37 280 "$h1$R"; F8_JOB=$TAU BORROW=true t 1 "H's memory stays kept" 8 48
st 28 200 "$h4$R"'queue 1: ticket\n'; F8_JOB=$TAU BORROW=true t 1 "a waiting ticket (H, e2n-3c) goes first" 8 48
st 28 200 "$h4$R$R"; F8_JOB=$TAU t 1 "16 F8 slots run: a third job is refused" 8 48
st 8 40 ""; touch $T/$TAU.outside; F8_JOB=$TAU t 75 "run ahead by now.sh: the chain's job waits" 8 48
touch $T/$TAU.done; F8_JOB=$TAU t 0 "done: the chain's job ends well" 8 48
F8_RETRY= F8_NOW=1 F8_JOB=$TAU t 0 "the claiming runner is not stopped by its own marker" 8 48
rm -f $T/$TAU.done; F8_NOW=1 F8_RETRY= F8_JOB=$TAU t 0 "... nor by the claim" 8 48
# an old caller (screens-r.sh: no F8_RETRY, name only in the command): a claimed step it must not repeat
old(){ F8_JOB= F8_RETRY= bash $A 8 48 --room-test x -o $T/$TAU.time y; }
touch $T/$TAU.done; old; [ $? = 0 ] && echo "ok   old caller: done, ends well" || { echo "FAIL old caller done"; f=1; }
rm -f $T/$TAU.done; ( command sleep 3; touch $T/$TAU.done ) & start=$SECONDS; F8_POLL=1 F8_JOB= F8_RETRY= bash $A 8 48 --room-test x -o $T/$TAU.time y; rc=$?
[ $rc = 0 ] && [ $((SECONDS - start)) -ge 3 ] && echo "ok   old caller: waits for the claimed step, then ends well" || { echo "FAIL old caller wait rc $rc"; f=1; }
rm -f $T/$TAU.done $T/$TAU.outside; st 44 224 "$h4"; old; [ $? = 1 ] && echo "ok   old caller: no claim, admission decides (no room: 1)" || { echo "FAIL old caller without claim"; f=1; }
# the chain's own job(), with F8's lock and admit.sh as they are and a command that must not run
J=$(mktemp -d); mkdir -p $J/lock; rm -f $J/ran; n=X-target-tau
( O=$J; W=$(cd $(dirname $0)/../../.. && pwd); log(){ :; }; printf 'shift 5; exec "$@"
' > $J/f8lock; F8LOCK="bash $J/f8lock"; export F8_O=$J
  eval "$(sed -n '/^job(){/,/^  touch \$O\/\$n.failed/p' $(dirname $0)/common.sh)"
  touch $J/$n.outside; ( sleep 4; touch $J/$n.done; rm $J/$n.outside ) &
  sleep(){ command sleep 2; }; job $n 8 48 touch $J/ran ) > $J/out 2>&1; rc=$?
[ $rc = 0 ] && [ ! -e $J/ran ] && [ -f $J/$n.done ] && echo "ok   chain job(): submitted before now.sh finished, ends well, command never run" || { echo "FAIL chain job(): rc $rc $(ls $J) $(tail -3 $J/out)"; f=1; }
# critical priority for tau and screens (2026-12-06): submitted at once even with a ticket waiting and no room
c(){ want=$1; shift; bash $A "$2" "$3" --crit-test; rc=$?; [ $rc = $want ] && echo "ok   $1" || { echo "FAIL $1: rc $rc, want $want"; f=1; }; }
rm -f $T/*.outside $T/*.done; st 44 300 "$h4"'queue 1: ticket
'; F8_JOB=B-calibrator-tau c 0 "tau, a ticket waits and no room: submitted at critical priority" 8 48
F8_JOB=B-calibrator-screen-r3-luno-7 c 0 "a screen too" 8 48
F8_JOB=B-calibrator-tau c 1 "more than 48 GB is not a brief step" 8 64
F8_JOB=B-calibrator-shards-train c 1 "a shard job keeps the old path" 8 48
F8_CRITICAL=0 F8_JOB=B-calibrator-tau c 1 "F8_CRITICAL=0: the old path" 8 48
st 44 300 '  16 slots 96 GB pid 2: x f8-20261128/y
'; F8_JOB=B-calibrator-tau c 1 "F8's own cap of 16 slots still holds" 8 48
# the coordinator, 2026-12-06 23:40: S-calibrator's train shards critical; the UHF reserve dropped (default 0)
rm -f $T/*-shards-train.*; st 44 300 "$h4"; F8_JOB=S-calibrator-shards-train c 0 "S-calibrator's train shards: critical" 8 64
F8_JOB=A-calibrator-shards-train c 1 "another arm's train shards: not critical" 8 64
st 32 176 '  12 slots 96 GB pid 3: x sband
'; F8_UHF_SLOTS= F8_UHF_GB= F8_JOB=X-target-shards-validation t 0 "no reserve: 8 slots fit at 32 booked" 8 64
F8_JOB=X-target-shards-validation t 1 "with the old reserve of 16 they do not" 8 64
st 32 176 '  12 slots 96 GB pid 3: x sband
queue 1: ticket
'; F8_UHF_SLOTS= F8_UHF_GB= F8_JOB=X-target-shards-validation t 1 "no reserve, a ticket waits: a job that is not critical waits" 8 64
# a shard job run out of order: only with its claim and as the claiming runner
rm -f $T/*-shards-train.*; touch $T/B-calibrator-shards-train.begun $T/allow-P-calibrator; st 8 40 ""
PC=P-calibrator-shards-train
F8_JOB=$PC t 1 "P-calibrator waits for B-calibrator by the order" 8 64
touch $T/$PC.outside; F8_NOW=1 F8_JOB=$PC t 0 "claimed and run by the claiming runner: starts" 8 64
F8_NOW= F8_JOB=$PC t 75 "the chain's own submitted job: waits for the claim" 8 64
rm $T/$PC.outside; F8_NOW=1 F8_JOB=$PC t 1 "no claim: the order holds even for F8_NOW" 8 64
# now3.sh's guard: one pattern per step (2026-12-04: the tau process matched a screen's name)
N3=$(dirname $0)/now3.sh; V=/home/gijs/Worktrees/rang/f8-flagger/.venv/bin/python; Q=/home/gijs/rang-data/outputs/f8-20261128
tau="$V examples/f6_tau.py $Q/A-calibrator/tau --class calibrator --train-dir $Q/A-calibrator/train --shards $Q/A-calibrator/shards --level 70"
scr="$V examples/f7_gdrop_arms.py $Q/A-calibrator/screen-luno-MAIN_7.json --method $Q/A-calibrator/method.json --set luno:MAIN_7"
g(){ want=$1; shift; printf '%s
' "$2" | bash $N3 --runs $1; rc=$?; [ $rc = $want ] && echo "ok   now3 guard: $3" || { echo "FAIL now3 guard: $3 (rc $rc)"; f=1; }; }
g 0 A-calibrator-tau "$tau" "tau runs: tau is seen"
g 1 A-calibrator-screen-luno-7 "$tau" "tau runs, screen not: the screen is not seen"
g 1 A-calibrator-screen-r3-luno-7 "$tau" "tau runs: R3 is not seen"
g 0 A-calibrator-screen-luno-7 "$scr" "the screen runs: it is seen"
g 1 A0-calibrator-screen-luno-7 "$scr" "A0 is not A"
g 1 A-calibrator-tau "bash -c grep examples/f6_tau.py $Q/A-calibrator/tau " "a shell that only mentions it"
exit $f
