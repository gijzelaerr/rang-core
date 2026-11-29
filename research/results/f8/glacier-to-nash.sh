#!/bin/bash
# F8: after glacier-f4era.sh is done, copy its shards into nash's run root (f6_shards' done
# markers then skip them there) and remove them from glacier (coordinator's rule).
set -eu
G=D:/rang/outputs/20261128-f8
[ -f $G/glacier-f4era.done ] || { echo "glacier chain not done"; exit 1; }
[ -f $G/glacier-a0.done ] || { echo "glacier-a0.sh not done"; exit 1; }
cd $G && tar cf - */shards | C:/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes gijs@nash.ru.ac.za \
  'cd ~/rang-data/outputs/f8-20261128 && ionice -c3 tar xf - && echo copied'
L=$(find */shards -type f | wc -l)
R=$(C:/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes gijs@nash.ru.ac.za 'cd ~/rang-data/outputs/f8-20261128 && find */shards -type f -newer d/copy.done | wc -l')
echo "files glacier $L, nash $R"; [ "$L" -le "$R" ] && rm -rf $G/*/shards && echo "removed from glacier"
