# SPDX-License-Identifier: MIT
# #173: the flag stage on a copy of UHF gate run D with D's pre-flag flags
# usage: [MS=... FLAGVER=... O=...] bash flag.sh <spy|plain>
set -u
ARM=$1
. ~/rang-data/outputs/20261209-profile-full/common.sh
FLAGVER=${FLAGVER:-rang_flag_20261127T155237Z}
O=${O:-$R/flag-$ARM}; mkdir -p $O; cd $O; : > notes.txt
restore $FLAGVER
evict
sed 's#^  strategy: firstpass_UHF.yaml#  strategy: '$R'/D/cfg/firstpass_UHF.yaml#; s#^  stages: .*#  stages: [flag]#' $R/D/cfg/uhf-dev.yaml > cfg.yaml
if [ $ARM = spy ]; then
  launch 10 $V/py-spy record --native --idle --threads --subprocesses --rate ${RATE:-25} --format raw -o spy.txt -- $V/rang-core flag cfg.yaml $MS --run-dir run
else
  launch 10 $V/rang-core flag cfg.yaml $MS --run-dir run
fi
