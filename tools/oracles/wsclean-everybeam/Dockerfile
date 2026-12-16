# WSClean 3.8 with EveryBeam, for `-apply-primary-beam` (issue #167's WSClean read,
# research/pb-alpha-167.md section 6). The rang-wsclean-native images have no
# EveryBeam, so `-apply-primary-beam` is refused there. Portable build (not timed;
# EveryBeam and WSClean must agree on PORTABLE, which EveryBeam's checkavx.h checks),
# casacore from KERN as in tools/oracles/wsclean-native.
#
#   docker build --build-arg JOBS=6 -t rang-wsclean-everybeam:3.8-0.9.1 tools/oracles/wsclean-everybeam
#
# The EveryBeam and WSClean commits are written to /everybeam-commit.txt and
# /wsclean-commit.txt, the FetchContent dependencies to /wsclean-deps.txt.
FROM ubuntu:24.04
ARG KERN_PPA=ppa:kernsuite/kern-10
RUN apt-get update && apt-get install -y --no-install-recommends \
      software-properties-common gpg-agent ca-certificates \
    && add-apt-repository -y "$KERN_PPA" && apt-get update \
    && apt-get install -y --no-install-recommends \
      build-essential cmake git time pkg-config python3 python3-dev pybind11-dev wget \
      casacore-dev=3.7.1-1kern1 libfftw3-dev libgsl-dev libhdf5-dev libcfitsio-dev \
      liblapack-dev libblas-dev libopenmpi-dev libboost-filesystem-dev \
      libboost-program-options-dev libboost-system-dev libboost-date-time-dev libboost-test-dev \
      libxml2-dev libeigen3-dev
ARG EVERYBEAM_TAG=v0.9.1
ARG WSCLEAN_TAG=v3.8
ARG JOBS=
RUN git clone --depth 1 --branch "$EVERYBEAM_TAG" --recurse-submodules --shallow-submodules \
      https://git.astron.nl/RD/EveryBeam.git /src/everybeam \
    && git -C /src/everybeam rev-parse HEAD > /everybeam-commit.txt \
    && cmake -S /src/everybeam -B /src/eb-build -DCMAKE_BUILD_TYPE=Release \
         -DBUILD_WITH_PYTHON=OFF -DBUILD_TESTING=OFF -DPORTABLE=ON \
    && cmake --build /src/eb-build -j "${JOBS:-$(nproc)}" \
    && cmake --install /src/eb-build && ldconfig \
    && cp /src/eb-build/CMakeCache.txt /everybeam-cmakecache.txt \
    && rm -rf /src/everybeam /src/eb-build
RUN git clone --depth 1 --branch "$WSCLEAN_TAG" --recurse-submodules --shallow-submodules \
      https://gitlab.com/aroffringa/wsclean.git /src/wsclean \
    && git -C /src/wsclean rev-parse HEAD > /wsclean-commit.txt \
    && cmake -S /src/wsclean -B /src/build -DCMAKE_BUILD_TYPE=Release -DPORTABLE=ON \
         -DCMAKE_PREFIX_PATH=/usr/local \
    && cmake --build /src/build -j "${JOBS:-$(nproc)}" \
    && cmake --install /src/build && ldconfig \
    && for d in /src/build/_deps/*-src; do \
         echo "$(basename "$d" -src) $(git -C "$d" rev-parse HEAD 2>/dev/null || echo none)"; \
       done > /wsclean-deps.txt \
    && cp /src/build/CMakeCache.txt /wsclean-cmakecache.txt \
    && rm -rf /src \
    && wsclean -version | tee /wsclean-version.txt | grep -q "EveryBeam is available"
