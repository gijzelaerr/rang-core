# The three cases of #485's bench, one after the other (run under one lock).
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "1 4096" "4 1024" "16 256"; do bash $HERE/run509.sh $c "$@"; done
