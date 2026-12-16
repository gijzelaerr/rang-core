#!/usr/bin/env bash
# A1 m32 Tricolour 0.2.1 arm for host-185-167 (WSL ext4 copy; docker, no network).
set -u
W=$HOME/rang-scratch/20261216-host185-a1
mkdir -p $W
[ -d "$W/a1-full-m32.ms" ] || cp -r /mnt/d/rang/outputs/20261216-host185-a1/data/a1-full-m32.ms "$W/"
cp /mnt/d/rang/outputs/20261216-host185-a1/f64/mk_rfi_flagging_calibrator_fields_firstpass.yaml "$W/strategy.yaml"
echo "START $(date -Is)"
s=$(date +%s.%N)
docker run --rm --network none --user $(id -u):$(id -g) -e HOME=/tmp --tmpfs /tmp -v "$W:/work" -w /work \
  rang-tricolour:0.2.1-e1 tricolour -c /work/strategy.yaml -fs polarisation -dc DATA -dpm /work/a1-full-m32.ms
rc=$?
echo "END $(date -Is) rc=$rc wall $(echo "$(date +%s.%N) - $s" | bc) s"
exit $rc
