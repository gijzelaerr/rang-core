#!/usr/bin/env bash
set -euo pipefail
D=/home/gijs/rang-data/oracles/wsclean-native-nash
TAG=localhost/rang-wsclean-native-nash-fftw:3.7
cd "$D"; date --iso-8601=seconds; sha256sum Dockerfile.fftw
t0=$(date +%s)
podman build --build-arg JOBS="${JOBS:-6}" -f Dockerfile.fftw -t "$TAG" .
t1=$(date +%s); echo "podman_build_s $((t1 - t0))"
rm -f img-fftw.tar; podman save --format docker-archive -o img-fftw.tar "$TAG"
apptainer build -F rang-wsclean-native-nash-fftw_3.7.sif docker-archive://"$D"/img-fftw.tar
sha256sum img-fftw.tar rang-wsclean-native-nash-fftw_3.7.sif; rm -f img-fftw.tar
S=rang-wsclean-native-nash-fftw_3.7.sif
apptainer exec $S cat /fftw-sha256.txt /fftw-ldd.txt
apptainer exec $S python3 -c "import ctypes; l=ctypes.CDLL('libfftw3f.so.3'); print((ctypes.c_char*80).in_dll(l,'fftwf_version').value.decode())"
echo BUILD-DONE
