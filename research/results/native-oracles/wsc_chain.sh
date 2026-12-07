#!/usr/bin/env bash
# native-oracles: WSClean 3.7 KERN SIF against the nash-native SIF on #65's smoke
# (300 s, 74,214 rows) with #65's cut argv for image 1 (4,096^2, 2", DATA,
# auto-mask 10): dirty (-niter 0) pairs for correctness, then the cleaned image
# timed in two interleaved rounds, both gridders. One shared hold of 16 slots;
# not pinned (cores 20-35 are another job's). Each run on a fresh arm copy.
set -euo pipefail
H=/home/gijs/Worktrees/rang/native-oracles/research/results/selfcal-caracal-65
R=/home/gijs/rang-data/outputs/20261207-native-oracles
PY=/home/gijs/rang-data/oracles/rang-nash/venv-baseline/bin/python
declare -A SIF=([kern]=/home/gijs/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
                [native]=/home/gijs/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif
                [nfftw]=/home/gijs/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash-fftw_3.7.sif)
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16
one() {  # build grid niter tag
  local b=$1 g=$2 n=$3 tag=$4 run=$R/wsc/$4
  rm -rf "$run"; mkdir -p "$run/out"
  "$PY" "$H/prep.py" arm "$R/smoke-base.ms" "$run/run.ms" > "$run/prep.out"
  local go=(); [ "$g" = wg ] && go=(-use-wgridder)
  { echo "build=$b grid=$g niter=$n sif=${SIF[$b]}"; date --iso-8601=seconds; uptime; } > "$run/provenance.txt"
  ( cd "$run/out" && python3 "$H/measure.py" "$run/measure.json" -- \
      apptainer exec "${SIF[$b]}" wsclean -name "$run/out/img" \
      -field 3 -data-column DATA -weight briggs 0 -size 4096 4096 -padding 1.3 \
      -scale 2asec -niter "$n" -gain 0.1 -mgain 0.9 -pol I \
      -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 10 \
      -fit-spectral-pol 2 -save-source-list -no-mfs-weighting \
      -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 \
      "${go[@]}" "$run/run.ms" > "$run/wsclean.log" 2>&1 ) || echo "rc=$?" >> "$run/provenance.txt"
  rm -rf "$run/run.ms"
  echo "$tag $(python3 -c "import json;m=json.load(open('$run/measure.json'));print(m.get('wall_s'),m.get('peak_rss_gb'),m.get('exit_code'),m.get('cpu_s'),m.get('neighbour_cores_mean'))")"
}
for g in ws wg; do for b in kern native nfftw; do one $b $g 0 dirty-$b-$g; done; done
for g in wg ws; do for b in kern native nfftw; do one $b $g 1000000 r1-$b-$g; done; done
for g in ws wg; do for b in nfftw native kern; do one $b $g 1000000 r2-$b-$g; done; done
echo CHAIN-DONE
