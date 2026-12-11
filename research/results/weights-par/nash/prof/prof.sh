#!/bin/bash
# $1 binary in bin/, $2 new run label
R=$HOME/rang-data/outputs/20261210-weights-par
d=$R/prof/$2; mkdir "$d" || exit 1
s=$(date +%s.%N)
"$R/bin/$1" -name "$d/img" -size 3072 3072 -scale 3asec -weight briggs -0.3 -niter 0 \
  -channels-out 8 -join-channels -data-column CORRECTED_DATA -no-update-model-required -j 8 -field 3 \
  ~/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms > "$d/out.txt" 2>&1
echo "rc $? $(python3 -c "print(round($(date +%s.%N)-$s,1))") s"; grep -E "PROF|s weights|wall|rror" "$d/out.txt"
