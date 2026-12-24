#!/bin/bash
# SPDX-License-Identifier: MIT
# Remove one Measurement Set this amendment made: exact literal paths only. Images and logs stay.
case $1 in
  q37-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q37-1/run.ms" ;;
  q37-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q37-2/run.ms" ;;
  q37-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q37-3/run.ms" ;;
  q38-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q38-1/run.ms" ;;
  q38-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q38-2/run.ms" ;;
  q38-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/q38-3/run.ms" ;;
  rW-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rW-1/run.ms" ;;
  rW-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rW-2/run.ms" ;;
  rW-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rW-3/run.ms" ;;
  post-q37-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q37-1/post/score-Q.ms" ;;
  post-q37-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q37-2/post/score-Q.ms" ;;
  post-q37-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q37-3/post/score-Q.ms" ;;
  post-q38-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q38-1/post/score-Q.ms" ;;
  post-q38-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q38-2/post/score-Q.ms" ;;
  post-q38-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-q38-3/post/score-Q.ms" ;;
  rF-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rF-1/run.ms" ;;
  rF-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rF-2/run.ms" ;;
  rF-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/rF-3/run.ms" ;;
  post-rF-1) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-rF-1/post/score-R.ms" ;;
  post-rF-2) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-rF-2/post/score-R.ms" ;;
  post-rF-3) rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/post-rF-3/post/score-R.ms" ;;
  *) echo "no literal path for $1"; exit 2 ;;
esac
