#!/bin/bash
# R3 pre-check chain (caracal-compare-430, 2026-12-18). Run inside one shared heavy_lock hold.
# For each copy: snapshot input, flag_spw (CASA 5.8), static mask (rfimasker, uvrange 0~1000),
# AOFlagger 2.13 firstpass_QUV.rfis (as CARACal's flag worker calls it), snapshot after each.
# Note (2026-12-19, post hoc): as committed, the r2 pass runs AOFlagger with -fields 0, which in
# r2.ms is J1744-5144, not J1939-6342: a no-op (log-r2-aoflagger-fields0-noop.txt, 0 baselines).
# The r2 AOFlagger step was run again by hand with -fields 1 (J1939-6342) under a shared hold,
# 2026-12-18 17:32:42-17:32:47 SAST (log-r2-aoflagger.txt, 61 baselines), and snap-r2-3aoflagger.npy
# retaken (17:32:47). That command line was not logged (chain-r2-fields1.log is empty); the
# replay equals K's saved flag_after bit for bit (analyse.log), which checks its result.
set -euo pipefail
RR=/home/gijs/rang-data/outputs/20261218-r3-precheck
IMG=/home/gijs/rang-data/oracles/caracal-1.2.2/images
INP=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/runs/K/input
PY=/home/gijs/rang-data/oracles/caracal-1.2.2/venv/bin/python
S=$RR/scripts
cd $RR
sha256sum $INP/firstpass_QUV.rfis $INP/meerkat.rfimask.npy $IMG/stimela_aoflagger_1.2.0.sif $IMG/stimela_rfimasker_1.7.0.sif $IMG/stimela_casa_1.7.1.sif
date -Is; $PY $S/make_copies.py /home/gijs/rang-data/outputs/20261214-caracal-compare-R3/ms/1752217944.ms /home/gijs/rang-data/outputs/20261216-caracal-compare-R2/runs/K/msdir/1735268787-cal.ms $RR
mkdir -p $RR/home
for c in r2 r3; do
  if [ $c = r3 ]; then FIELDS=0,1; else FIELDS=0; fi
  date -Is; $PY $S/snap.py $c.ms snap-$c-0input.npy
  date -Is; apptainer exec --bind $RR --env HOME=$RR/home $IMG/stimela_casa_1.7.1.sif casa --nologger --nogui --log2term --nocrashreport -c $S/flag_spw.py $RR/$c.ms > log-$c-flag_spw.txt 2>&1
  $PY $S/snap.py $c.ms snap-$c-1spw.npy
  date -Is; apptainer exec --bind $RR,$INP $IMG/stimela_rfimasker_1.7.0.sif mask_ms.py --mask $INP/meerkat.rfimask.npy --accumulation_mode or --memory 4096 --uvrange 0~1000 $RR/$c.ms > log-$c-mask.txt 2>&1
  $PY $S/snap.py $c.ms snap-$c-2mask.npy
  date -Is; apptainer exec --bind $RR,$INP $IMG/stimela_aoflagger_1.2.0.sif aoflagger -j 4 -column DATA -fields $FIELDS -strategy $INP/firstpass_QUV.rfis -auto-read-mode $RR/$c.ms > log-$c-aoflagger.txt 2>&1
  echo "$c aoflagger baseline images: $(grep -c 'Processing next baseline' log-$c-aoflagger.txt)"
  $PY $S/snap.py $c.ms snap-$c-3aoflagger.npy
done
date -Is; echo CHAIN-DONE
