#!/bin/bash
# SPDX-License-Identifier: MIT
# find-maxima on the fix, S3 replays: uncapped pairs twice (interleaved), then the limits of section 8.4.
B=/d/rang/tmp/20261202-gemmem
V=$B/scripts/verify-run2.sh
ARMS="fix=$B/bin/fix-gemclean.exe fm=$B/bin/fm-gemclean.exe"
bash $V fm1 $ARMS -- "def none -multiscale-cache-gb 30" "fou none -multiscale-cache-gb 30"
bash $V fm2 $ARMS -- "def none -multiscale-cache-gb 30" "fou none -multiscale-cache-gb 30"
bash $V fmL fm=$B/bin/fm-gemclean.exe -- "def 14.5" "def 16" "fou 18"
