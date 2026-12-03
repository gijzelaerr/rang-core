#!/bin/bash
# F8 guard on glacier (the coordinator, 2026-12-03), read-only on nash: exits with a message when
# (1) a GPU driver (glacier-train-a / -b / -cal) has died without having logged that it finished;
# (2) a job trained on the GPU has no result HOURS hours after its shards were done on nash (copy, hash,
#     queue and training included): B, C, S and P (.external: neither .gpu-done nor .gpu-failed),
#     A and A0 (no train .done or .failed). C waits for B's shards.
# (3) nash cannot be read for 2 hours. Every round leaves a line in guard.log.
G=/d/rang/outputs/20261128-f8; HOURS=${HOURS:-8}; miss=0
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes gijs@nash.ru.ac.za"
alive(){ ps -ef | grep -qE "bash C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/$1.sh *$"; }  # the driver itself, not a shell that only mentions it
while :; do
  for d in "a chain.log" "a2 chain.log" "b chain-b.log" "cal chain-cal.log"; do set -- $d
    [ -f $G/glacier-train-$1.out ] && ! alive glacier-train-$1 && ! tail -n 400 $G/$2 | tac | grep -m1 -E "glacier-train-$1 (start|finished)" | grep -q finished && { echo "GPU DRIVER DEAD: glacier-train-$1"; tail -3 $G/$2; exit 1; }; done
  o=$($N "cd ~/rang-data/outputs/f8-20261128; H=$HOURS; "'
    late(){ [ -f $1 ] && [ $(( $(date +%s) - $(stat -c %Y $1) )) -gt $((H*3600)) ]; }
    for K in target calibrator; do
      for a in B C S P; do n=$a-$K-train; [ -f $n.external ] || continue; s=$a; [ $a = C ] && s=B
        [ -f $n.gpu-done ] || [ -f $n.gpu-failed ] || { late $s-$K-shards-train.done && echo "LATE $n: no GPU result after $H h"; }; done
      for a in A A0; do n=$a-$K-train; [ -f $n.done ] || [ -f $n.failed ] || { late $a-$K-shards-train.done && echo "LATE $n: no GPU result after $H h"; }; done
    done; echo READ' 2>/dev/null < /dev/null)
  if echo "$o" | grep -q READ; then miss=0; else miss=$((miss+1)); fi
  echo "$(date +%FT%T) $(echo "$o" | tr '\n' ' ') misses $miss" >> $G/guard.log
  echo "$o" | grep -q LATE && { echo "$o" | grep LATE; exit 1; }
  [ $miss -ge 12 ] && { echo "nash unreadable for 2 h"; exit 1; }
  sleep 600
done
