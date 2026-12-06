#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# V5 on nash (research/v5-obit.md section 11, post hoc 2026-12-06): rebuild Obit dc26694 with
# the dim[5] patch (tools/oracles/obit, -march=native on nash) with rootless podman, and turn it
# and nash's own WSClean 3.7 image (PORTABLE=OFF, built on nash 2026-11-18) into Apptainer
# images, so each imager runs as a direct child of the timed command (nice and ionice inherited,
# the lock's meter sees it). Run under the heavy lock (shared, 8 slots).
set -euo pipefail
W=$HOME/Worktrees/rang/v5-obit
R=$HOME/rang-data/outputs/20261206-v5-obit/build
B=$HOME/Build/tmp/20261206-v5-obit
mkdir -p "$R" "$B"
cd "$W/tools/oracles/obit"
/usr/bin/time -v -o "$R/obit-build.time" podman build --build-arg OBIT_JOBS=8 \
  -t rang-obit:dc26694-p1 . > "$R/obit-build.log" 2>&1
podman run --rm rang-obit:dc26694-p1 sh -c 'cat /obit-commit.txt; wc -l < /obit-tasks.txt; grep -c warning /obit-make.log; ls -l /src/Obit/ObitSystem/Obit/bin/MFImage; sha256sum /src/Obit/ObitSystem/Obit/bin/MFImage /src/Obit/ObitSystem/Obit/TDF/MFImage.TDF; grep -n "dim\[1\] = dim\[2\]" /src/Obit/ObitSystem/Obit/src/ObitDConCleanVisMF.c; tail -1 /obit-py.log' > "$R/obit-image.txt" 2>&1
for img in rang-obit:dc26694-p1 rang-wsclean-native:3.7; do
  n=${img/:/_}
  podman save -o "$B/$n.tar" "localhost/$img"
  apptainer build -F "$R/$n.sif" "docker-archive://$B/$n.tar" > "$R/$n.sif.log" 2>&1
  rm -f "$B/$n.tar"
  sha256sum "$R/$n.sif" >> "$R/sif-sha256.txt"
done
apptainer exec "$R/rang-wsclean-native_3.7.sif" sh -c 'wsclean --version | head -2; cat /wsclean-commit.txt' > "$R/wsclean-image.txt" 2>&1
apptainer exec "$R/rang-obit_dc26694-p1.sif" cat /src/Obit/ObitSystem/Obit/TDF/MFImage.TDF > "$R/MFImage.TDF"
echo IMAGES-DONE
