#!/bin/bash
# F8: copy an arm's shards nash -> glacier in one zstd-compressed tar stream (the coordinator, 2026-12-04: the link
# gives about 4 MB/s, the shards compress 2.6-3.4x with zstd -1). zstd on nash (/usr/bin/zstd 1.5.5), Python 3.14's
# standard-library compression.zstd on glacier. Only shards whose file or sidecar glacier lacks are sent; every
# shard is hashed against its sidecar afterwards and a bad one is sent again (twice at most); the GPU driver
# hashes the whole set again before it trains. Usage: zcopy.sh ARM-CLASS ROLE...   (e.g. P-calibrator train train-twins)
set -u
. $(dirname $0)/space.sh
x=$1; shift; K=${x#*-}; G=/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
log(){ echo "$(date +%FT%T) $*" | tee -a $G/chain-cal.log; }
for r in "$@"; do S=$G/$x/shards/$K/$r; mkdir -p $S; w=$G/$x-$r.z
  for try in 1 2 3; do
    $N "cd $R/$x/shards/$K/$r && for f in *.sha256; do echo \"\$(cat \$f) \${f%.sha256}\"; done; echo END" < /dev/null | tr -d '\r' > $w.sums
    [ "$(tail -1 $w.sums)" = END ] || { sleep 60; continue; }
    sed -i '$d' $w.sums; : > $w.get
    while read -r h n; do [ "$(sha256sum < $S/$n.npz 2>/dev/null | cut -c1-64)" = "$h" ] || printf '%s.npz\n%s.sha256\n' $n $n >> $w.get; done < $w.sums
    k=$(( $(wc -l < $w.get) / 2 )); log "$x $r zcopy try $try: $(wc -l < $w.sums) shards on nash, $k to send"
    [ $k = 0 ] && break
    t0=$(date +%s); b0=$(du -sk $S | cut -f1)
    $N "cd $R/$x/shards/$K/$r && tar cf - -T - | nice -n 19 zstd -1 -T4 -q -c" < $w.get \
      | python -c "import sys, shutil, compression.zstd as z; shutil.copyfileobj(z.ZstdFile(sys.stdin.buffer), sys.stdout.buffer, 1 << 22)" \
      | tar xf - -C $S
    dt=$(( $(date +%s) - t0 )); mb=$(( ($(du -sk $S | cut -f1) - b0) / 1024 ))
    log "$x $r zcopy: $k shards, $mb MB in $dt s ($(( mb / (dt > 0 ? dt : 1) )) MB/s on disk)"
  done
done
