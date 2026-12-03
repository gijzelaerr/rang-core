#!/bin/bash
# F8: admission rules of admit.sh against made-up lock states (no job is started, nothing is queued).
A=$(dirname $0)/admit.sh; T=$(mktemp -d); export F8_O=$T LOCK_STATUS=$T/status E3C_STATUS=$T/e3c.md; f=0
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
exit $f
