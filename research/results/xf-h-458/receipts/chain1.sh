#!/bin/bash
R=$HOME/rang-data/outputs/20261215-xf-458
cd $R
bash nash.sh copy && bash nash.sh caltables && bash nash.sh setjy && bash nash.sh arm casa && bash nash.sh score
echo "CHAIN1 END rc=$?"
