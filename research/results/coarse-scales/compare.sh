#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# compare.sh: SHA-256 of every FITS file of each control against the same run with the binary of
# origin/main (research/coarse-scales.md, section 3a): the run without the flag is the same bytes.
set -u
O=${CS_OUT:-D:/rang/tmp/20261207-coarse-scales}
for set in P D A; do
  for f in "$O/runs/$set-c"/g-*.fits; do
    a=$(sha256sum "$f" | cut -d' ' -f1)
    b=$(sha256sum "$O/runs/$set-c-base/$(basename "$f")" | cut -d' ' -f1)
    [ "$a" = "$b" ] && same=same || same=DIFFERENT
    echo "$set-c $(basename "$f") $a $same"
  done
done
