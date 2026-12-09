# SPDX-License-Identifier: MIT
# campaign.sh <smoke|cal|timing|threads>: the runs of research/results/flag-overlap (nash),
# each in its own shared heavy-lock hold at nice 19 / ionice -c3
B=~/Build/tmp/20261209-flag-overlap; R=~/rang-data/outputs/20261209-flag-overlap
S=~/Worktrees/rang/flag-overlap/research/results/flag-overlap
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
src() { [ $1 = main ] && echo ~/Worktrees/rang/flag-overlap-main || echo ~/Worktrees/rang/flag-overlap; }
arm() {  # arm <arm> <slots> <fixture> <tag> [dev_bench args]
  local a=$1 s=$2; shift 2
  (cd $(src $a) && $L --slots $s --mem 12 -- $N bash $S/bench.sh $a "$@")
}
case $1 in
  smoke) arm main 8 dev-smoke chain
         arm branch 9 dev-smoke chain --expect $R/dev-smoke-chain-main/bench.json ;;
  cal)   arm main 8 dev-cal cal
         arm branch 9 dev-cal cal --expect $R/dev-cal-cal-main/bench.json ;;
  timing) for k in 1 2; do
            arm main 8 dev-smoke flag$k --stages flag
            arm branch 9 dev-smoke flag$k --stages flag --expect $R/dev-smoke-flag$k-main/bench.json
          done ;;
  threads) for t in 1 16; do
             (cd $(src branch) && $L --slots $((t + 1)) --mem 12 -- $N env PHASE_OUT=$R/threads$t.phases.jsonl \
               $B/branch-venv/bin/python tools/dev_bench.py dev-smoke --stages flag --threads $t \
               --rang-core $B/branch-venv/bin/rang-core-timed --out $R/dev-smoke-threads$t-branch \
               --expect $R/dev-smoke-flag1-branch/bench.json)
           done ;;
  calflag) # dev-cal's MS flagged with D's strategy, page cache dropped first (rang-core-evict);
          # run 1 was moved to $R/run1 before run 2, whose branch arm compares with run 1's main
          for a in main branch; do
            s=8; [ $a = branch ] && s=9
            (cd $(src $a) && $L --slots $s --mem 16 -- $N env PHASE_OUT=$R/calflag-$a.phases.jsonl \
              $B/$a-venv/bin/python tools/dev_bench.py dev-cal --stages flag --threads 8 \
              --rang-core $B/$a-venv/bin/rang-core-evict --out $R/dev-cal-flag-$a \
              $([ $a = branch ] && echo --expect $R/run1/dev-cal-flag-main/bench.json))
          done ;;
esac
echo CAMPAIGN_DONE $1
