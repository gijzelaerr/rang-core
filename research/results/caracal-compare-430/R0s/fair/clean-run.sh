#!/bin/bash
# SPDX-License-Identifier: MIT
# Remove one run directory of this campaign: exact literal paths only.
case $1 in
  probe-old) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/probe-old" ;;
  probe-node1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/probe-node1" ;;
  smoke-wheel) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/smoke-wheel" ;;
  smoke-v3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/smoke-v3" ;;
  r2-Q) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r2-Q" ;;
  r2-W) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r2-W" ;;
  r2-V) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r2-V" ;;
  r3-Q) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r3-Q" ;;
  r3-W) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r3-W" ;;
  r3-V) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/r3-V" ;;
  search-ms) rm -rf -- "/home/gijs/rang-data/outputs/20261221-fair-430/search/run.ms" ;;
  *) echo "no literal path for $1"; exit 2 ;;
esac
