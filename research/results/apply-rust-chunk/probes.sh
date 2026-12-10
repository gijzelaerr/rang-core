#!/bin/bash
R=~/rang-data/outputs/20261210-apply-rust-chunk; cd $R
./probe.sh ov1 0; ./probe.sh ser1 1; ./probe.sh ov2 0; ./probe.sh ser2 1; ./probe.sh spy-ov 0 spy
