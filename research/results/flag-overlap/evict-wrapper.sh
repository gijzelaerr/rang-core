#!/bin/sh
# SPDX-License-Identifier: MIT
# rang-core-evict (beside a venv's python): drop the MS's page cache, as the full-size profile
# did, then run rang-core under phase_timer.py; argv as rang-core's (<stage> <config> <ms> ...)
V=$(dirname "$0")
for f in "$3"/table.f*; do dd if="$f" iflag=nocache count=0 status=none; done
sync
exec "$V/python" ~/Build/tmp/20261209-flag-overlap/phase_timer.py "$@"
