#!/usr/bin/env bash
# native-oracles: WSClean 3.7 built on nash for nash's CPU (-DPORTABLE=OFF,
# -march=native), rootless podman from tools/oracles/wsclean-native/Dockerfile,
# then an apptainer SIF. Run inside a heavy_lock hold of JOBS slots.
set -euo pipefail
D=/home/gijs/rang-data/oracles/wsclean-native-nash
JOBS=${JOBS:-6}
TAG=localhost/rang-wsclean-native-nash:3.7
cd "$D"
date --iso-8601=seconds
sha256sum Dockerfile
t0=$(date +%s)
podman build --build-arg JOBS="$JOBS" -t "$TAG" .
t1=$(date +%s); echo "podman_build_s $((t1 - t0))"
podman image inspect "$TAG" --format '{{.Id}}'
rm -f img.tar
podman save --format docker-archive -o img.tar "$TAG"
apptainer build -F rang-wsclean-native-nash_3.7.sif docker-archive://"$D"/img.tar
t2=$(date +%s); echo "sif_s $((t2 - t1))"
sha256sum img.tar rang-wsclean-native-nash_3.7.sif
rm -f img.tar
for f in wsclean-commit.txt wsclean-march.txt wsclean-cmakecache.txt; do
  apptainer exec rang-wsclean-native-nash_3.7.sif cat /$f > "$D/$f"
done
apptainer exec rang-wsclean-native-nash_3.7.sif wsclean -version | head -8
apptainer exec rang-wsclean-native-nash_3.7.sif sh -c 'dpkg -l | grep -E "casacore-dev|libfftw3-dev|libcasa-tables|libfftw3-single"'
echo BUILD-DONE
