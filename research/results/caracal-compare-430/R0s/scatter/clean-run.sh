#!/bin/bash
# SPDX-License-Identifier: MIT
# Remove one Measurement Set this chain made: exact literal paths only. Images and logs stay.
R=/home/gijs/rang-data/outputs/20261221-q-scatter-430; [ -d "$R" ] || exit 2
case $1 in
  s1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/s1/run.ms" ;;
  s2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/s2/run.ms" ;;
  s3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/s3/run.ms" ;;
  c1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/c1/run.ms" ;;
  c2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/c2/run.ms" ;;
  c3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/c3/run.ms" ;;
  post-s1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-s1/post/score-Q.ms" ;;
  post-s2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-s2/post/score-Q.ms" ;;
  post-s3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-s3/post/score-Q.ms" ;;
  post-c1) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-c1/post/score-Q.ms" ;;
  post-c2) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-c2/post/score-Q.ms" ;;
  post-c3) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-c3/post/score-Q.ms" ;;
  post-iC) rm -rf -- "/home/gijs/rang-data/outputs/20261221-q-scatter-430/post-iC/post/score-Q.ms" ;;
  *) echo "no literal path for $1"; exit 2 ;;
esac
