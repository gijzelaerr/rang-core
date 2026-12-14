#!/bin/bash
# chain1.sh COMMIT: setup, source, full-size scorer check, one after another.
cd ~/rang-data/outputs/20261212-dev-img-eso || exit 1
./setup.sh "$1" > logs/setup.log 2>&1 || { echo "exit 1 setup $(date -Is)" > logs/chain1.done; exit 1; }
./source.sh > logs/source.out 2>&1 || { echo "exit 1 source $(date -Is)" > logs/chain1.done; exit 1; }
./fullsize.sh > logs/fullsize.out 2>&1
echo "exit $? fullsize $(date -Is)" > logs/chain1.done
