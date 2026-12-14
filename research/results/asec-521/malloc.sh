#!/bin/bash
# SPDX-License-Identifier: MIT
# asec-521: after drive.sh, one run of each arm with glibc malloc told to
# keep large blocks on the heap (no mmap for them, no trim), by environment
# variables only: the system-time lead of cal-hot-517. Not timing runs of
# the decision rule.
cd /home/gijs/rang-data/outputs/20261214-asec-521 || exit 1
until grep -q "DRIVE DONE" drive.log; do sleep 20; done
export ENV521="MALLOC_MMAP_MAX_=0 MALLOC_TRIM_THRESHOLD_=68719476736 GLIBC_TUNABLES=glibc.malloc.mmap_max=0:glibc.malloc.trim_threshold=68719476736"
./nash.sh time main malloc
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/main-malloc/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/main-malloc/dev-cal.ms.flagversions
./nash.sh time branch malloc
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-malloc/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-malloc/dev-cal.ms.flagversions
echo "MALLOC DONE $(date -Is)"
