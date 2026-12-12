# The four shapes of #476's table in one hold:
#   python tools/heavy_lock.py run -- bash all511.sh   (from this directory)
for shape in "4 4096 0 gt" "4 4096 0 full" "64 64 2016 full" "64 64 2016 gt"; do
  bash run511.sh $shape
done
