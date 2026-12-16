#!/usr/bin/env bash
# DD17 readings at head (amendment 2): K1, K2, K3, A (O-X cap 500), W, N_conv. Shared holds; S is timed separately.
R=D:/rang/outputs/20261215-dd17-420
O=D:/rang/outputs
X=$R/readings
H=C:/Users/gijsm/Worktrees/rang/dd-lm-420
MAINPY=C:/Users/gijsm/Worktrees/rang/dd17-k1-main/.venv/Scripts/python.exe
D=tools/oracles/dd17/dd17.py
J="bash $R/scripts/job.sh"
export STAGE_WT=$H
OSKY=$O/dd9-20261126/O/sky.npy; M0C=$O/dd7-20261125/b/sky.npy; RM=$O/dd7-20261125/models/RM.npy
lane1() {
  for c in "OX O $OSKY" "OF O $M0C" "real real $RM"; do set -- $c
    $J r-K1-$1-head 8 20 -- $D point $X K1-$1-head $2 $3 jacobi --cap 500
    STAGE_PY=$MAINPY $J r-K1-$1-main 8 20 -- $H/$D point $X K1-$1-main $2 $3 jacobi --cap 500
    $J r-K1-$1-same 1 2 -- $D same $X/K1-$1-head.npz $X/K1-$1-main.npz $X/K1-$1.json
  done
  for k in 1 5 20 100; do $J r-K2-lm-$k 8 20 -- $D point $X K2-OX-lm-$k O $OSKY joint_lm --cap $k --stop 0.99; done
  $J r-K2 4 20 -- $D k2 $X
  echo LANE1-DONE
}
lane2() {
  $J r-A-OX-J 8 20 -- $D point $X A-OX-J O $OSKY jacobi --cap 500
  $J r-A-OX-GS 8 20 -- $D point $X A-OX-GS O $OSKY gauss-seidel --cap 500
  $J r-A-OX-LM 8 20 -- $D point $X A-OX-LM O $OSKY joint_lm --cap 500
  $J r-W-OF-LM 8 20 -- $D point $X W-OF-LM O $M0C joint_lm --cap 500
  $J r-W-OF-GS 8 20 -- $D point $X W-OF-GS O $M0C gauss-seidel --cap 500
  $J r-K3-lm 8 20 -- $D point $X K3-OX-lm O $OSKY joint_lm --cap 2000 --stop 2.0
  $J r-K3-gs 8 20 -- $D point $X K3-OX-gs O $OSKY gauss-seidel --cap 2000 --stop 2.0
  $J r-K3 2 8 -- $D k3 $X
  echo LANE2-DONE
}
lane3() {
  $J r-nconv-O 8 24 -- $D nconv $X/nconv-OX O-X
  $J r-nconv-B 8 24 -- $D nconv $X/nconv-BX B-X
  echo LANE3-DONE
}
case ${1:-all} in all) lane1 & lane2 & wait; lane3 ;; *) $1 ;; esac
echo READINGS-DONE
