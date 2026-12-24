#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# g7-nash section 10 (amendment 2): WSClean 3.8 built on nash exactly as the 3.7 SIF
# (research/results/native-oracles/build_wsclean.sh, rootless podman from
# tools/oracles/wsclean-native/Dockerfile, -DPORTABLE=OFF, then an apptainer SIF), with only
# WSCLEAN_TAG=v3.8. Its own directory, so nothing next to the 3.7 SIF is overwritten. The podman
# cache is kept (no --no-cache, no --pull), so the base and apt layers are 3.7's if still cached.
# Run inside a heavy_lock hold of JOBS slots:
#   heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash build38.sh
set -euo pipefail
D=/home/gijs/rang-data/oracles/wsclean-native-nash-3.8
D37=/home/gijs/rang-data/oracles/wsclean-native-nash
JOBS=${JOBS:-8}
TAG=localhost/rang-wsclean-native-nash:3.8
SIF=rang-wsclean-native-nash_3.8.sif
mkdir -p "$D"
cp "$D37/Dockerfile" "$D/Dockerfile"
cd "$D"
date --iso-8601=seconds
sha256sum Dockerfile "$D37/Dockerfile"
t0=$(date +%s)
podman build --build-arg WSCLEAN_TAG=v3.8 --build-arg JOBS="$JOBS" -t "$TAG" .
t1=$(date +%s); echo "podman_build_s $((t1 - t0))"
podman image inspect "$TAG" --format '{{.Id}}'
rm -f img.tar
podman save --format docker-archive -o img.tar "$TAG"
apptainer build -F "$SIF" docker-archive://"$D"/img.tar
t2=$(date +%s); echo "sif_s $((t2 - t1))"
sha256sum img.tar "$SIF"
rm -f img.tar
for f in wsclean-commit.txt wsclean-deps.txt wsclean-cmakecache.txt; do
  apptainer exec "$SIF" cat /$f > "$D/$f"
done
apptainer exec "$SIF" wsclean -version | head -8
for s in "$D37/rang-wsclean-native-nash_3.7.sif" "$SIF"; do
  echo "== $s"
  apptainer exec "$s" sh -c 'gcc --version | head -1; dpkg-query -W -f "\${Package} \${Version}\n" | LC_ALL=C sort' > "$D/pkgs-$(basename "$s" .sif).txt"
  apptainer exec "$s" sh -c 'ldd /usr/local/bin/wsclean' > "$D/ldd-$(basename "$s" .sif).txt"
done
diff "$D/pkgs-rang-wsclean-native-nash_3.7.txt" "$D/pkgs-rang-wsclean-native-nash_3.8.txt" > "$D/pkgs.diff" && echo "packages: identical" || echo "packages: differ (pkgs.diff)"
echo BUILD-DONE
