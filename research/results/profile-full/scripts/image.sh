# SPDX-License-Identifier: MIT
# #146: one full-size image (D's image stage: 6,144^2 x 3", average_channels 4, 8 ch joined,
# multiscale) on current main; input the 1GC corrected data (apply.sh) and D's flags before selfcal
# usage: [MS=... FLAGVER=... COLUMN=... SIZE=... SCALE=... O=...] bash image.sh <spy|plain> [mem]
set -u
ARM=$1; MEM=${2:-96}
. ~/rang-data/outputs/20261209-profile-full/common.sh
FLAGVER=${FLAGVER:-rang_selfcal_20261128T123304Z}; COLUMN=${COLUMN:-CORRECTED_DATA}
O=${O:-$R/image-$ARM}; mkdir -p $O; cd $O; : > notes.txt
restore $FLAGVER
evict
$V/python - <<PY
import yaml
c = yaml.safe_load(open("$R/D/cfg/uhf-dev.yaml"))
c["flag"]["strategy"] = "$R/D/cfg/firstpass_UHF.yaml"
c["image"]["column"] = "$COLUMN"
c["image"]["extra_args"] = ["-memory-report"]
if "${SIZE:-}":
    c["image"]["size"] = [int("${SIZE:-0}")] * 2
if "${SCALE:-}":
    c["image"]["scale"] = "${SCALE:-}"
c["data"]["memory_limit_gb"] = $MEM
c["run"]["stages"] = ["image"]
yaml.safe_dump(c, open("cfg.yaml", "w"), sort_keys=False)
PY
if [ $ARM = spy ]; then
  launch 15 $V/py-spy record --native --idle --threads --subprocesses --rate ${RATE:-10} --format raw -o spy.txt -- $V/rang-core image cfg.yaml $MS --run-dir run
else
  launch 15 $V/rang-core image cfg.yaml $MS --run-dir run
fi
