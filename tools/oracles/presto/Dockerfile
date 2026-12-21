# PRESTO (Ransom) built from source as the pulsar/transient oracle for #19
# (research/presto-pin-2026-12-05.md, issue #69). A tool image: nothing in it is
# copied into snelkat, and nothing in snelkat runs it yet.
#
#   docker build -t rang-presto:6.4.0 tools/oracles/presto
#   docker build --build-arg PRESTO_TAG=v6.3.3 -t rang-presto:6.3.3 tools/oracles/presto
#
# Portable build (no -march=native): the I/O tools (prepsubband, prepfold) are
# unaffected by it, and a native build differs from a portable one at roundoff.
# Built with MPI so that mpiprepsubband exists (the conda-forge package has none).
# pgplot5 is in Ubuntu's multiverse.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN sed -i 's/^Components: main restricted universe$/Components: main restricted universe multiverse/' \
      /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
      build-essential git ca-certificates pkg-config gfortran time \
      libfftw3-bin libfftw3-dev libgsl-dev liberfa-dev pgplot5 libglib2.0-dev \
      libcfitsio-bin libcfitsio-dev libpng-dev libx11-dev ghostscript \
      libopenmpi-dev openmpi-bin python3-dev python3-venv \
    && rm -rf /var/lib/apt/lists/*
ENV VIRTUAL_ENV=/opt/presto PATH=/opt/presto/bin:$PATH \
    LD_LIBRARY_PATH=/opt/presto/lib/x86_64-linux-gnu:/opt/presto/lib \
    LIBRARY_PATH=/opt/presto/lib/x86_64-linux-gnu:/opt/presto/lib \
    PGPLOT_DIR=/usr/lib/pgplot5 PGPLOT_FONT=/usr/lib/pgplot5/grfont.dat
RUN python3 -m venv /opt/presto \
    && pip install --no-cache-dir --index-url https://pypi.org/simple \
      meson meson-python ninja numpy pytest hypothesis
ARG PRESTO_TAG=v6.4.0
ARG JOBS=4
RUN git clone --depth 1 --branch "$PRESTO_TAG" https://github.com/scottransom/presto.git /src/presto \
    && git -C /src/presto rev-parse HEAD > /presto-commit.txt \
    && cd /src/presto \
    && meson setup build --prefix=/opt/presto \
    && meson compile -C build -j "$JOBS" \
    && meson install -C build \
    && pip install --no-cache-dir --index-url https://pypi.org/simple ./python
WORKDIR /src/presto
