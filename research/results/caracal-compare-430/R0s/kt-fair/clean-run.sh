#!/bin/bash
# SPDX-License-Identifier: MIT
# Remove scratch of this chain only: exact literal paths.
case $1 in
  smoke) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/smoke" ;;
  r1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1" ;;
  r2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2" ;;
  r3-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3/K/msdir" ;;
  *) echo "no literal path for $1"; exit 2 ;;
esac
