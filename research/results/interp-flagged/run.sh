#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #446: the CASA side in rang-o-casa:6.7.6.14. Usage: run.sh RUN [build|apply|all]
set -euo pipefail
run=$(realpath "$1"); what=${2:-all}
code=$(cd "$(dirname "$0")" && pwd)
image=rang-o-casa:6.7.6.14
ctr() {
  docker run --rm --user "$(id -u):$(id -g)" --network none \
    --tmpfs /tmp -e HOME=/tmp -e OMP_NUM_THREADS=1 \
    -v "$code:/code:ro" -v "$run:/run" -w /run "$image" \
    /opt/casa/bin/python -I /code/casa_side.py "$@"
}
mkdir -p "$run"
if [ "$what" = build ] || [ "$what" = all ]; then ctr build /run; fi
if [ "$what" = apply ] || [ "$what" = all ]; then ctr apply /run; fi
