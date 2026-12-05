#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# multinode-4: dask-jobqueue SLURMCluster on the rootless-podman Slurm 24.11 cluster of
# research/multinode-2.md (1 login/controller + 2 nodes), running tests/test_dask.py's
# test_slurm_dask_workers_equal_one_process inside the controller. One CPU per node,
# so the two worker jobs of each stage land on n1 and n2. Run on nash under the heavy lock:
#   python3 ~/Github/rang/tools/heavy_lock.py run --slots 6 --mem 22 -- nice -n 19 ionice -c3 bash dask_slurm_containers.sh
set -uo pipefail
source ~/.rang-env.sh
WT=$HOME/Worktrees/rang/multinode-4
R=$HOME/rang-data/outputs/20261205-multinode-4/slurm
SH=$R/shared
mkdir -p $SH
CL=$WT/tools/oracles/multinode/cluster/slurm_cluster.sh
export CTL_CPUS=4 CTL_MEM_MB=8000
t0=$(date +%s)
bash $CL up $SH 2 1 6000 $WT $HOME/.local/share/uv/python > $R/up.log 2>&1 || { echo "up failed"; tail -20 $R/up.log; bash $CL down; exit 1; }
echo "cluster up in $(( $(date +%s) - t0 )) s"
cd $SH
t1=$(date +%s)
bash $CL exec env PYTHONDONTWRITEBYTECODE=1 RAYON_NUM_THREADS=2 $WT/.venv/bin/python -m pytest -v -p no:cacheprovider \
  $WT/tests/test_dask.py -k slurm_dask --basetemp=$SH/pt -rs > $R/pytest.log 2>&1
rc=$?
echo "pytest rc $rc in $(( $(date +%s) - t1 )) s"
tail -5 $R/pytest.log
bash $CL exec sacct -X -o JobID,JobName,NodeList,State,Elapsed,AllocCPUS -n > $R/sacct.txt 2>&1
cat $R/sacct.txt | head -20
bash $CL down
exit $rc
