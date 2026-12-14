#!/bin/bash
cd $HOME/rang-data/outputs/20261215-xf-458
bash nash.sh arm B Kcross par rang && mv score.json score-casa-only.json && bash nash.sh score
echo "CHAIN2 END rc=$?"
