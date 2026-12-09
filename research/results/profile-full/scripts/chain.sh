# SPDX-License-Identifier: MIT
# after copy.sh: flag profile (8 slots), regenerate 1GC (16 slots), image profile (16 slots); each its own booking
set -u
R=~/rang-data/outputs/20261209-profile-full; cd $R
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
end=$(( $(date +%s) + 2*3600 ))
while [ ! -s logs/copy.rc ] && [ $(date +%s) -lt $end ]; do sleep 60; done
[ "$(cat logs/copy.rc 2>/dev/null)" = 0 ] || { echo "copy not done"; exit 1; }
echo "flag start $(date -u +%FT%TZ)"
$L --slots 8 --mem 32 -- nice -n 19 ionice -c3 bash flag.sh spy > logs/flag.log 2>&1
echo "flag rc $(cat flag-spy/rc) $(date -u +%FT%TZ)"
[ -e STOP ] && exit 0
$L --slots 16 --mem 48 -- nice -n 19 ionice -c3 bash apply.sh > logs/apply.log 2>&1
echo "apply rc $(cat apply/rc) $(date -u +%FT%TZ)"
[ "$(cat apply/rc)" = 0 ] || exit 1
[ -e STOP ] && exit 0
. ./image.env
$L --slots 16 --mem 110 -- nice -n 19 ionice -c3 env RATE=$RATE bash image.sh spy 96 > logs/image.log 2>&1
echo "image rc $(cat image-spy/rc) $(date -u +%FT%TZ)"
echo CHAIN_DONE
