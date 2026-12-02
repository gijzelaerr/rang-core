#!/bin/bash
# SPDX-License-Identifier: MIT
# One exclusive hold: S3L with the fix, then the S3 byte-identity replays.
O=/d/rang/tmp/20261202-gemmem
GEM=$O/bin/fix-gemclean.exe bash $O/scripts/measure.sh fix /c/Users/gijsm/Worktrees/rang/gemclean-mem S3L
bash $O/scripts/ident.sh $O/bin/now-gemclean.exe $O/bin/fix-gemclean.exe s3
