#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# mfimage-diag (research/v5-obit.md section 12): rebuild the V5 Obit image (dc26694 with the
# dim[5] patch, tools/oracles/obit, -march=native) with rootless podman exactly as V5 did on
# nash, and turn it and nash's WSClean 3.7 podman image into Apptainer images.
# Run under the heavy lock (shared, 8 slots).
set -euo pipefail
W=$HOME/Worktrees/rang/mfimage-diag
R=$HOME/rang-data/outputs/20261208-mfimage-diag/build
B=$HOME/Build/tmp/20261208-mfimage-diag
mkdir -p "$R" "$B"
cd "$W/tools/oracles/obit"
/usr/bin/time -v -o "$R/obit-build.time" podman build --build-arg OBIT_JOBS=8 \
  -t rang-obit:dc26694-p1 . > "$R/obit-build.log" 2>&1
podman run --rm rang-obit:dc26694-p1 sh -c 'cat /obit-commit.txt; ls -l /src/Obit/ObitSystem/Obit/bin/MFImage; sha256sum /src/Obit/ObitSystem/Obit/bin/MFImage /src/Obit/ObitSystem/Obit/TDF/MFImage.TDF; grep -n "dim\[1\] = dim\[2\]" /src/Obit/ObitSystem/Obit/src/ObitDConCleanVisMF.c' > "$R/obit-image.txt" 2>&1
for img in rang-obit:dc26694-p1 rang-wsclean-native:3.7; do
  n=${img/:/_}
  podman save -o "$B/$n.tar" "localhost/$img"
  apptainer build -F "$R/$n.sif" "docker-archive://$B/$n.tar" > "$R/$n.sif.log" 2>&1
  rm -f "$B/$n.tar"
  sha256sum "$R/$n.sif" >> "$R/sif-sha256.txt"
done
apptainer exec "$R/rang-wsclean-native_3.7.sif" sh -c 'wsclean --version | head -2; cat /wsclean-commit.txt; sha256sum $(command -v wsclean)' > "$R/wsclean-image.txt" 2>&1
apptainer exec "$R/rang-obit_dc26694-p1.sif" cat /src/Obit/ObitSystem/Obit/TDF/MFImage.TDF > "$R/MFImage.TDF"
echo IMAGES-DONE
