#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# DD16 WSClean 3.7 facet steps on the matched four-correlation copy, with the
# gains in DIR/NAME.h5 (-apply-facet-solutions, -feather-size 0):
#   MODE resid: the corrupted facet predict of DIR/full-model.fits, then the
#               flat-gain facet image of DATA - MODEL (arms O, RW; G4 b);
#   MODE data:  the flat-gain facet image of DATA (G4 a).
# Output DIR/NAME-image-pb.fits. Usage: step16_image.sh SCRATCH DIR REGIONS NAME MODE
source "$(dirname "$0")/common16.sh"
s=$1; d=$2; reg=$3; name=$4; mode=$5; log="$d/$name-image.log"; : > "$log"
cp "$reg" "$s/facets.reg"; cp "$d/$name.h5" "$s/$name.h5"
facets=(-facet-regions /w/facets.reg -apply-facet-solutions "/w/$name.h5" amplitude000,phase000)
common=(-weight natural -niter 0 -feather-size 0 -no-update-model-required)
if [ "$mode" = resid ]; then
  cp "$d/full-model.fits" "$s/po$name-model.fits"; cp "$d/full-model.fits" "$s/po$name-model-pb.fits"
  wsc "$s" "$log" -predict -name "/w/po$name" "${grid[@]}" "${facets[@]}" /w/sub4.ms
  py - "$s/sub4.ms" <<'PY'
import sys, casacore.tables as pt
t = pt.table(sys.argv[1], readonly=False, ack=False)
t.putcol("CORRECTED_DATA", t.getcol("DATA") - t.getcol("MODEL_DATA")); t.close()
PY
  wsc "$s" "$log" -name "/w/$name" "${grid[@]}" "${facets[@]}" "${common[@]}" -data-column CORRECTED_DATA /w/sub4.ms
else
  wsc "$s" "$log" -name "/w/$name" "${grid[@]}" "${facets[@]}" "${common[@]}" -data-column DATA /w/sub4.ms
fi
cp "$s/$name-image-pb.fits" "$d/$name-image-pb.fits"
rm -f "$s/$name"-*.fits "$s/po$name"-*.fits
