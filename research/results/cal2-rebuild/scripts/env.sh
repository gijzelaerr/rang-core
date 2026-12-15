# Sourced by every cal2-rebuild driver (nash).
R=$HOME/rang-data/outputs/20261215-cal2-rebuild
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
NICE="nice -n 19 ionice -c3"
PY="$R/src/.venv/bin/python -I"
HELD="$R/src/examples/gemclean_heldout_real.py"
Z=$R/data/eso137-pilot/ESO137/ms1_target.zarr
COMMIT=4eea9dff5846a6ebb42067705c28890e8b44d7ec
