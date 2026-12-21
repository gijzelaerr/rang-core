#!/bin/bash
# SPDX-License-Identifier: MIT
# Remove scratch of this chain only: exact literal paths.
case $1 in
  smoke) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/smoke" ;;
  r1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1" ;;
  r1b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1b" ;;
  r1c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1c" ;;
  r2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2" ;;
  r2b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2b" ;;
  r2c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2c" ;;
  r3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3" ;;
  r3-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3/K/msdir" ;;
  r3b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3b" ;;
  r3b-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3b/K/msdir" ;;
  r3c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3c" ;;
  r3c-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3c/K/msdir" ;;
  r1-120) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1-120" ;;
  r1-120b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1-120b" ;;
  r1-120c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r1-120c" ;;
  r2-120) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2-120" ;;
  r2-120b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2-120b" ;;
  r2-120c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r2-120c" ;;
  r3-120) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120" ;;
  r3-120-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120/K/msdir" ;;
  r3-120b) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120b" ;;
  r3-120b-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120b/K/msdir" ;;
  r3-120c) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120c" ;;
  r3-120c-msdir) rm -rf -- "/home/gijs/rang-data/outputs/20261221-tier1-K-fair/r3-120c/K/msdir" ;;
  *) echo "no literal path for $1"; exit 2 ;;
esac
